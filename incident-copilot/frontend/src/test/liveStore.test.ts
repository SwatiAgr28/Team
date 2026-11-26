import { describe, it, expect } from 'vitest';
import { liveStoreReducer, initialLiveState } from '../hooks/useLiveStore';
import type { IncidentItem } from '../api/types';

describe('LiveStore Reducer', () => {
  it('handles WS_WINDOW_SCORE and updates rolling scores and detector threshold', () => {
    const action = {
      type: 'WS_WINDOW_SCORE' as const,
      payload: {
        window_start: new Date().toISOString(),
        score: 0.78,
        threshold: 0.65,
        is_anomaly: true,
      },
    };

    const nextState = liveStoreReducer(initialLiveState, action);
    expect(nextState.scores.length).toBe(1);
    expect(nextState.scores[0].score).toBe(0.78);
    expect(nextState.scores[0].threshold).toBe(0.65);
    expect(nextState.scores[0].is_anomaly).toBe(true);
    expect(nextState.currentScore).toBe(0.78);
    expect(nextState.currentThreshold).toBe(0.65);
    expect(nextState.detectorState.windows_scored).toBe(1);
  });

  it('handles WS_METRICS and updates telemetry buffer', () => {
    const action = {
      type: 'WS_METRICS' as const,
      payload: {
        demo_app: {
          cpu_percent: 42.5,
          memory_rss_mb: 256.0,
          p95_latency_ms: 120.0,
          error_rate_5xx: 0.05,
        },
        copilot_host: {
          cpu_percent: 12.0,
          memory_percent: 34.0,
        },
        db: {
          active_connections: 5,
        },
      },
    };

    const nextState = liveStoreReducer(initialLiveState, action);
    expect(nextState.metrics.length).toBe(1);
    expect(nextState.metrics[0].cpu_demo).toBe(42.5);
    expect(nextState.metrics[0].p95_latency).toBe(120.0);
    expect(nextState.metrics[0].error_rate_5xx).toBe(0.05);
  });

  it('handles WS_INCIDENT_OPENED and prepends to open and recent lists', () => {
    const mockIncident: IncidentItem = {
      id: 42,
      started_at: new Date().toISOString(),
      ended_at: null,
      status: 'open',
      severity: 'high',
      peak_score: 0.89,
      anomalous_windows: 3,
      error_count: 140,
      title: 'Error spike on GET /checkout',
      rca_status: 'running',
      rca_mode: 'mock',
      rca_model: 'claude-sonnet-5-5',
      tokens_in: 0,
      tokens_out: 0,
      est_cost_usd: 0,
      summary: null,
    };

    const action = {
      type: 'WS_INCIDENT_OPENED' as const,
      payload: mockIncident,
    };

    const nextState = liveStoreReducer(initialLiveState, action);
    expect(nextState.openIncidents.length).toBe(1);
    expect(nextState.openIncidents[0].id).toBe(42);
    expect(nextState.recentIncidents.length).toBe(1);
    expect(nextState.recentIncidents[0].id).toBe(42);
  });

  it('handles WS_INCIDENT_CLOSED and removes from open list while updating recent status', () => {
    const openInc: IncidentItem = {
      id: 42,
      started_at: new Date().toISOString(),
      ended_at: null,
      status: 'open',
      severity: 'high',
      peak_score: 0.89,
      anomalous_windows: 3,
      error_count: 140,
      title: 'Error spike on GET /checkout',
      rca_status: 'done',
      rca_mode: 'mock',
      rca_model: 'claude-sonnet-5-5',
      tokens_in: 0,
      tokens_out: 0,
      est_cost_usd: 0,
      summary: null,
    };

    const stateWithIncident = {
      ...initialLiveState,
      openIncidents: [openInc],
      recentIncidents: [openInc],
    };

    const action = {
      type: 'WS_INCIDENT_CLOSED' as const,
      payload: {
        incident_id: 42,
        status: 'resolved',
      },
    };

    const nextState = liveStoreReducer(stateWithIncident, action);
    expect(nextState.openIncidents.length).toBe(0);
    expect(nextState.recentIncidents.length).toBe(1);
    expect(nextState.recentIncidents[0].status).toBe('resolved');
  });
});
