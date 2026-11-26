// Phase 9: Global reactive live store with rolling 30-minute telemetry buffers

import { createContext, useContext, useEffect, useReducer, ReactNode } from 'react';
import type {
  HealthResponse,
  IncidentItem,
  SavingsResponse,
  ScoreItem,
  WSEvent,
} from '../api/types';
import { api } from '../api/client';
import { useWebSocket } from './useWebSocket';

export interface VolumePoint {
  time: string;
  ts: number;
  INFO: number;
  WARNING: number;
  ERROR: number;
  CRITICAL: number;
  total: number;
}

export interface MetricPoint {
  time: string;
  ts: number;
  cpu_demo: number;
  mem_demo: number;
  p95_latency: number;
  error_rate_5xx: number;
  cpu_host: number;
  mem_host: number;
  db_connections: number;
}

export interface LiveStoreState {
  health: HealthResponse | null;
  scores: ScoreItem[];
  volume: VolumePoint[];
  metrics: MetricPoint[];
  savings: SavingsResponse | null;
  openIncidents: IncidentItem[];
  recentIncidents: IncidentItem[];
  detectorState: {
    state: 'warming_up' | 'ready';
    warmup_progress: number;
    windows_scored: number;
  };
  currentScore: number;
  currentThreshold: number;
  isLoading: boolean;
}

export type LiveAction =
  | { type: 'INIT_HEALTH'; payload: HealthResponse }
  | { type: 'INIT_SCORES'; payload: ScoreItem[] }
  | { type: 'INIT_VOLUME'; payload: VolumePoint[] }
  | { type: 'INIT_METRICS'; payload: MetricPoint[] }
  | { type: 'INIT_SAVINGS'; payload: SavingsResponse }
  | { type: 'INIT_INCIDENTS'; payload: IncidentItem[] }
  | { type: 'WS_WINDOW_SCORE'; payload: any }
  | { type: 'WS_METRICS'; payload: any }
  | { type: 'WS_LOG_RATE'; payload: any }
  | { type: 'WS_SAVINGS'; payload: any }
  | { type: 'WS_DETECTOR_STATE'; payload: any }
  | { type: 'WS_INCIDENT_OPENED'; payload: IncidentItem }
  | { type: 'WS_INCIDENT_UPDATED'; payload: Partial<IncidentItem> & { incident_id: number } }
  | { type: 'WS_INCIDENT_CLOSED'; payload: { incident_id: number; status: string } }
  | { type: 'SET_LOADING'; payload: boolean };

const THIRTY_MINUTES_MS = 30 * 60 * 1000;

export const initialLiveState: LiveStoreState = {
  health: null,
  scores: [],
  volume: [],
  metrics: [],
  savings: null,
  openIncidents: [],
  recentIncidents: [],
  detectorState: {
    state: 'warming_up',
    warmup_progress: 0.0,
    windows_scored: 0,
  },
  currentScore: 0.0,
  currentThreshold: 0.65,
  isLoading: true,
};

export function liveStoreReducer(state: LiveStoreState, action: LiveAction): LiveStoreState {
  const cutoff = Date.now() - THIRTY_MINUTES_MS;

  switch (action.type) {
    case 'INIT_HEALTH':
      return {
        ...state,
        health: action.payload,
        detectorState: action.payload.detector,
      };

    case 'INIT_SCORES': {
      const filtered = action.payload.filter((s) => new Date(s.ts).getTime() >= cutoff);
      const latest = filtered[filtered.length - 1];
      return {
        ...state,
        scores: filtered,
        currentScore: latest?.score ?? state.currentScore,
        currentThreshold: latest?.threshold ?? state.currentThreshold,
      };
    }

    case 'INIT_VOLUME':
      return {
        ...state,
        volume: action.payload.filter((v) => v.ts >= cutoff),
      };

    case 'INIT_METRICS':
      return {
        ...state,
        metrics: action.payload.filter((m) => m.ts >= cutoff),
      };

    case 'INIT_SAVINGS':
      return { ...state, savings: action.payload };

    case 'INIT_INCIDENTS': {
      const open = action.payload.filter((inc) => inc.status === 'open');
      return {
        ...state,
        openIncidents: open,
        recentIncidents: action.payload.slice(0, 5),
      };
    }

    case 'WS_WINDOW_SCORE': {
      const d = action.payload;
      const ts = d.window_start || d.ts || new Date().toISOString();
      const newScore: ScoreItem = {
        id: state.scores.length + 1,
        ts,
        window_start: d.window_start || ts,
        window_end: d.window_end || ts,
        score: d.score,
        threshold: d.threshold,
        is_anomaly: d.is_anomaly,
        components: d.components || {},
        logs_count: d.logs_count || 0,
        error_count: d.error_count || 0,
      };

      const updatedScores = [...state.scores, newScore].filter(
        (s) => new Date(s.ts).getTime() >= cutoff
      );

      return {
        ...state,
        scores: updatedScores,
        currentScore: d.score,
        currentThreshold: d.threshold,
        detectorState: {
          ...state.detectorState,
          windows_scored: (state.detectorState.windows_scored || 0) + 1,
        },
      };
    }

    case 'WS_METRICS': {
      const d = action.payload;
      const demo = d.demo_app || {};
      const host = d.copilot_host || {};
      const db = d.db || {};
      const now = Date.now();

      const newPoint: MetricPoint = {
        time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
        ts: now,
        cpu_demo: demo.cpu_percent || demo.cpu_pct || 0,
        mem_demo: demo.memory_rss_mb || demo.mem_rss_mb || 0,
        p95_latency: demo.p95_latency_ms || 0,
        error_rate_5xx: demo.error_rate_5xx || 0,
        cpu_host: host.cpu_percent || host.cpu_pct || 0,
        mem_host: host.memory_percent || host.mem_pct || 0,
        db_connections: db.active_connections || db.active || 0,
      };

      const updatedMetrics = [...state.metrics, newPoint].filter((m) => m.ts >= cutoff);
      return { ...state, metrics: updatedMetrics };
    }

    case 'WS_LOG_RATE': {
      const d = action.payload;
      const now = Date.now();
      const newPoint: VolumePoint = {
        time: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
        ts: now,
        INFO: d.lines || 0,
        WARNING: 0,
        ERROR: 0,
        CRITICAL: 0,
        total: d.lines || 0,
      };

      const updatedVolume = [...state.volume, newPoint].filter((v) => v.ts >= cutoff);
      return { ...state, volume: updatedVolume };
    }

    case 'WS_SAVINGS':
      return {
        ...state,
        savings: state.savings ? { ...state.savings, ...action.payload } : action.payload,
      };

    case 'WS_DETECTOR_STATE':
      return {
        ...state,
        detectorState: {
          ...state.detectorState,
          ...action.payload,
        },
      };

    case 'WS_INCIDENT_OPENED': {
      const newInc = action.payload;
      const updatedOpen = [newInc, ...state.openIncidents.filter((i) => i.id !== newInc.id)];
      const updatedRecent = [newInc, ...state.recentIncidents.filter((i) => i.id !== newInc.id)].slice(0, 5);
      return {
        ...state,
        openIncidents: updatedOpen,
        recentIncidents: updatedRecent,
      };
    }

    case 'WS_INCIDENT_UPDATED': {
      const { incident_id, ...updates } = action.payload;
      const updateInc = (inc: IncidentItem) =>
        inc.id === incident_id ? { ...inc, ...updates } : inc;

      return {
        ...state,
        openIncidents: state.openIncidents.map(updateInc),
        recentIncidents: state.recentIncidents.map(updateInc),
      };
    }

    case 'WS_INCIDENT_CLOSED': {
      const { incident_id } = action.payload;
      return {
        ...state,
        openIncidents: state.openIncidents.filter((i) => i.id !== incident_id),
        recentIncidents: state.recentIncidents.map((i) =>
          i.id === incident_id ? { ...i, status: 'resolved' as const } : i
        ),
      };
    }

    case 'SET_LOADING':
      return { ...state, isLoading: action.payload };

    default:
      return state;
  }
}

const LiveStoreContext = createContext<LiveStoreState | null>(null);

export function LiveStoreProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(liveStoreReducer, initialLiveState);

  // Initial data loading from REST API
  useEffect(() => {
    let mounted = true;

    async function loadInitial() {
      try {
        const [health, stats, scores, savings, incidents, series] = await Promise.all([
          api.getHealth().catch(() => null),
          api.getStats(30).catch(() => null),
          api.getScores(30).catch(() => null),
          api.getSavings().catch(() => null),
          api.getIncidents({ limit: 10 }).catch(() => null),
          api.getMetricsSeries(30).catch(() => null),
        ]);

        if (!mounted) return;

        if (health) dispatch({ type: 'INIT_HEALTH', payload: health });
        if (scores?.scores) dispatch({ type: 'INIT_SCORES', payload: scores.scores });
        if (savings) dispatch({ type: 'INIT_SAVINGS', payload: savings });
        if (incidents?.items) dispatch({ type: 'INIT_INCIDENTS', payload: incidents.items });

        if (stats?.log_counts_per_minute) {
          const volPoints: VolumePoint[] = stats.log_counts_per_minute.map((m) => {
            const dt = new Date(m.minute);
            return {
              time: dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
              ts: dt.getTime(),
              INFO: m.by_level.INFO,
              WARNING: m.by_level.WARNING,
              ERROR: m.by_level.ERROR,
              CRITICAL: m.by_level.CRITICAL,
              total: m.total,
            };
          });
          dispatch({ type: 'INIT_VOLUME', payload: volPoints });
        }

        if (series) {
          const metricPoints: MetricPoint[] = (series.demo_app || []).map((d: any, idx: number) => {
            const dt = new Date(d.ts);
            const host = series.copilot_host?.[idx] || {};
            const db = series.db?.[idx] || {};
            return {
              time: dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' }),
              ts: dt.getTime(),
              cpu_demo: d.cpu_percent || 0,
              mem_demo: d.memory_rss_mb || 0,
              p95_latency: d.p95_latency_ms || 0,
              error_rate_5xx: d.error_rate_5xx || 0,
              cpu_host: host.cpu_percent || 0,
              mem_host: host.memory_percent || 0,
              db_connections: db.active_connections || 0,
            };
          });
          dispatch({ type: 'INIT_METRICS', payload: metricPoints });
        }
      } finally {
        if (mounted) dispatch({ type: 'SET_LOADING', payload: false });
      }
    }

    loadInitial();
    return () => {
      mounted = false;
    };
  }, []);

  // Subscribe to real-time WebSocket events
  useWebSocket('*', (event: WSEvent) => {
    switch (event.type) {
      case 'hello':
        if (event.data) {
          dispatch({ type: 'INIT_HEALTH', payload: event.data });
        }
        break;
      case 'window_score':
        dispatch({ type: 'WS_WINDOW_SCORE', payload: event.data });
        break;
      case 'metrics':
        dispatch({ type: 'WS_METRICS', payload: event.data });
        break;
      case 'log_rate':
        dispatch({ type: 'WS_LOG_RATE', payload: event.data });
        break;
      case 'savings':
        dispatch({ type: 'WS_SAVINGS', payload: event.data });
        break;
      case 'detector_state':
        dispatch({ type: 'WS_DETECTOR_STATE', payload: event.data });
        break;
      case 'incident_opened':
        dispatch({ type: 'WS_INCIDENT_OPENED', payload: event.data });
        break;
      case 'incident_updated':
        dispatch({ type: 'WS_INCIDENT_UPDATED', payload: event.data });
        break;
      case 'incident_closed':
        dispatch({ type: 'WS_INCIDENT_CLOSED', payload: event.data });
        break;
    }
  });

  return <LiveStoreContext.Provider value={state}>{children}</LiveStoreContext.Provider>;
}

export function useLiveStore(): LiveStoreState {
  const context = useContext(LiveStoreContext);
  if (!context) {
    throw new Error('useLiveStore must be used within a LiveStoreProvider');
  }
  return context;
}
