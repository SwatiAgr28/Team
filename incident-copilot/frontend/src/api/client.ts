// Phase 9: Typed API client for Incident Copilot REST API

import type {
  ChangesResponse,
  DetectorStats,
  EvalLatestResponse,
  EvalStatusResponse,
  FaultsResponse,
  HealthResponse,
  IncidentDetailResponse,
  IncidentItem,
  IncidentListResponse,
  IncidentLogsResponse,
  IncidentMetricsResponse,
  IncidentStepItem,
  LogSearchResponse,
  MetricsLatestResponse,
  MetricsSeriesResponse,
  SavingsResponse,
  ScoresResponse,
  SettingsData,
  SettingsResponse,
  StatsResponse,
  TemplateListResponse,
} from './types';

const API_BASE = '/api';

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const url = `${API_BASE}${path.startsWith('/') ? path : `/${path}`}`;
  const headers = {
    'Content-Type': 'application/json',
    ...(options?.headers || {}),
  };

  const res = await fetch(url, { ...options, headers });

  if (!res.ok) {
    let errorCode = 'UNKNOWN_ERROR';
    let errorMessage = `HTTP ${res.status} ${res.statusText}`;

    try {
      const errJson = await res.json();
      if (errJson?.error) {
        errorCode = errJson.error.code || errorCode;
        errorMessage = errJson.error.message || errorMessage;
      }
    } catch {
      // Ignore JSON parse error on non-JSON response
    }

    throw new ApiError(res.status, errorCode, errorMessage);
  }

  return res.json() as Promise<T>;
}

export const api = {
  // Health & Stats
  getHealth: () => request<HealthResponse>('/health'),
  getStats: (minutes = 30) => request<StatsResponse>(`/stats?minutes=${minutes}`),
  getSavings: () => request<SavingsResponse>('/savings'),
  getScores: (minutes = 30) => request<ScoresResponse>(`/scores?minutes=${minutes}`),

  // Incidents
  getIncidents: (params?: {
    status?: string;
    severity?: string;
    limit?: number;
    offset?: number;
  }) => {
    const q = new URLSearchParams();
    if (params?.status) q.set('status', params.status);
    if (params?.severity) q.set('severity', params.severity);
    if (params?.limit) q.set('limit', String(params.limit));
    if (params?.offset) q.set('offset', String(params.offset));
    return request<IncidentListResponse>(`/incidents?${q.toString()}`);
  },

  getIncident: (id: number) => request<IncidentDetailResponse>(`/incidents/${id}`),
  getIncidentSteps: (id: number) => request<IncidentStepItem[]>(`/incidents/${id}/steps`),
  getIncidentMetrics: (id: number) => request<IncidentMetricsResponse>(`/incidents/${id}/metrics`),
  getIncidentLogs: (id: number, params?: { level?: string; limit?: number }) => {
    const q = new URLSearchParams();
    if (params?.level) q.set('level', params.level);
    if (params?.limit) q.set('limit', String(params.limit));
    return request<IncidentLogsResponse>(`/incidents/${id}/logs?${q.toString()}`);
  },

  analyzeIncident: (id: number) =>
    request<{ status: string; incident_id: number; rca: any }>(`/incidents/${id}/analyze`, {
      method: 'POST',
    }),

  resolveIncident: (id: number) =>
    request<{ status: string; incident: IncidentItem }>(`/incidents/${id}/resolve`, {
      method: 'POST',
    }),

  // Logs & Templates
  searchLogs: (params: {
    level?: string;
    q?: string;
    template_id?: number;
    from?: string;
    to?: string;
    limit?: number;
    offset?: number;
  }) => {
    const q = new URLSearchParams();
    if (params.level) q.set('level', params.level);
    if (params.q) q.set('q', params.q);
    if (params.template_id !== undefined) q.set('template_id', String(params.template_id));
    if (params.from) q.set('from', params.from);
    if (params.to) q.set('to', params.to);
    if (params.limit) q.set('limit', String(params.limit));
    if (params.offset) q.set('offset', String(params.offset));
    return request<LogSearchResponse>(`/logs?${q.toString()}`);
  },

  getTemplates: (params?: { limit?: number; sort?: 'count' | 'recent' | 'new' }) => {
    const q = new URLSearchParams();
    if (params?.limit) q.set('limit', String(params.limit));
    if (params?.sort) q.set('sort', params.sort);
    return request<TemplateListResponse>(`/templates?${q.toString()}`);
  },

  // Metrics & Changes
  getMetricsLatest: () => request<MetricsLatestResponse>('/metrics/latest'),
  getMetricsSeries: (minutes = 30) => request<MetricsSeriesResponse>(`/metrics/series?minutes=${minutes}`),
  getChanges: (minutes = 120) => request<ChangesResponse>(`/changes?minutes=${minutes}`),

  // Faults Proxy
  getFaults: () => request<FaultsResponse>('/faults'),
  toggleFault: (name: string, state: 'on' | 'off', duration?: number) => {
    const q = duration ? `?duration=${duration}` : '';
    return request<{ name: string; active: boolean; message?: string }>(
      `/faults/${name}/${state}${q}`,
      { method: 'POST' }
    );
  },

  // Detector & Settings
  resetDetector: () =>
    request<{ status: string; detector: DetectorStats }>('/detector/reset', { method: 'POST' }),
  getSettings: () => request<SettingsResponse>('/settings'),
  updateSettings: (settings: Partial<SettingsData>) =>
    request<{ status: string; settings: SettingsData }>('/settings', {
      method: 'PATCH',
      body: JSON.stringify(settings),
    }),

  // Evaluation
  getEvalStatus: () => request<EvalStatusResponse>('/evaluation/status'),
  getEvalLatest: () => request<EvalLatestResponse>('/evaluation/latest'),
  runEvaluation: (mode: 'quick' | 'standard' | 'full' = 'quick') =>
    request<{ status: string; mode: string; message: string }>('/evaluation/run', {
      method: 'POST',
      body: JSON.stringify({ mode }),
    }),
};
