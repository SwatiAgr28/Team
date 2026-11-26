// Phase 9: TypeScript API schema types matching backend Pydantic models

export type Severity = 'low' | 'medium' | 'high' | 'critical';
export type IncidentStatus = 'open' | 'resolved';
export type RCAStatus = 'none' | 'queued' | 'running' | 'done' | 'failed' | 'skipped';

export interface CollectorStats {
  lines_seen: number;
  last_line_ts: string | null;
  lag_seconds: number;
  parse_errors: number;
  running: boolean;
}

export interface DetectorStats {
  state: 'warming_up' | 'ready';
  warmup_progress: number;
  windows_scored: number;
}

export interface SamplerStats {
  running: boolean;
  sampling_cycles: number;
  samples_collected: number;
  records_persisted: number;
  last_sample_ts: string | null;
}

export interface HealthResponse {
  ok: boolean;
  db: boolean;
  collector: CollectorStats;
  detector: DetectorStats;
  sampler: SamplerStats;
  llm_mode: string;
  version: string;
}

export interface LevelCounts {
  INFO: number;
  WARNING: number;
  ERROR: number;
  CRITICAL: number;
}

export interface MinuteLogCount {
  minute: string;
  total: number;
  by_level: LevelCounts;
}

export interface StatsResponse {
  minutes: number;
  window_seconds: number;
  counts_by_level: LevelCounts;
  log_counts_per_minute: MinuteLogCount[];
  current_score: number | null;
  threshold: number | null;
  logs_processed: number;
  windows_scored: number;
}

export interface SavingsResponse {
  logs_processed: number;
  llm_calls: number;
  windows_scored: number;
  incidents_opened: number;
  incidents_analyzed: number;
  incidents_skipped: number;
  naive_llm_calls: number;
  naive_batched_calls: number;
  reduction_vs_per_log_pct: number;
  tokens_in: number;
  tokens_out: number;
  est_cost_usd: number;
  est_naive_cost_usd: number;
}

export interface ScoreItem {
  id: number;
  ts: string;
  window_start: string;
  window_end: string;
  score: number;
  threshold: number;
  is_anomaly: boolean;
  components: Record<string, number>;
  logs_count: number;
  error_count: number;
}

export interface ScoresResponse {
  minutes: number;
  scores: ScoreItem[];
}

export interface RCAEvidence {
  source: string;
  observation: string;
  supports?: string;
}

export interface RCATimelineEvent {
  ts: string;
  event: string;
}

export interface RCARemediation {
  priority: number;
  action: string;
  command?: string | null;
}

export interface RCAResult {
  root_cause: string;
  category: string;
  confidence: number;
  summary: string;
  evidence: RCAEvidence[];
  timeline: RCATimelineEvent[];
  blast_radius: string;
  ruled_out: string[];
  remediation: RCARemediation[];
  missing_information: string[];
}

export interface IncidentSummary {
  window_start?: string;
  window_end?: string;
  top_templates?: Array<{
    template_id: number;
    template: string;
    baseline_per_window?: number;
    now_per_window?: number;
    ratio?: number;
    is_new?: boolean;
  }>;
  error_samples?: string[];
  affected_endpoints?: Array<{
    path: string;
    requests?: number;
    error_rate?: number;
    p50_ms?: number;
    p95_ms?: number;
  }>;
  signals?: string[];
  change_events?: Array<{
    id: number;
    ts: string;
    text: string;
  }>;
}

export interface IncidentItem {
  id: number;
  started_at: string;
  ended_at: string | null;
  status: IncidentStatus;
  severity: Severity;
  peak_score: number;
  anomalous_windows: number;
  error_count: number;
  title: string;
  rca_status: RCAStatus;
  rca_mode: string | null;
  rca_model: string | null;
  tokens_in: number;
  tokens_out: number;
  est_cost_usd: number;
  summary: IncidentSummary | null;
}

export interface IncidentListResponse {
  total: number;
  limit: number;
  offset: number;
  items: IncidentItem[];
}

export interface IncidentDetailResponse extends IncidentItem {
  rca: RCAResult | null;
  windows: Array<{
    window_start: string;
    window_end: string;
    score: number;
    threshold: number;
    is_anomaly: boolean;
    components?: Record<string, number>;
    logs_count?: number;
    error_count?: number;
  }>;
}

export interface IncidentStepItem {
  id: number;
  incident_id: number;
  idx: number;
  kind: 'tool_call' | 'tool_result' | 'thought' | 'final';
  tool?: string | null;
  input?: any;
  output_summary?: string | null;
  ts?: string | null;
}

export interface IncidentMetricsResponse {
  incident_id: number;
  window_start: string;
  window_end: string;
  demo_app: Array<{
    ts: string;
    cpu_percent: number;
    memory_rss_mb: number;
    active_threads: number;
    requests_per_second: number;
    p95_latency_ms: number;
    error_rate_5xx: number;
  }>;
  copilot_host: Array<{
    ts: string;
    cpu_percent: number;
    memory_percent: number;
    load_avg_1m: number;
  }>;
  db: Array<{
    ts: string;
    active_connections: number;
    idle_in_transaction: number;
    waiting_locks: number;
    longest_query_seconds: number;
  }>;
  tcp: {
    before?: Record<string, number>;
    during?: Record<string, number>;
  };
}

export interface LogItem {
  id: number;
  ts: string;
  level: string;
  service: string;
  message: string;
  template_id: number;
  method: string | null;
  path: string | null;
  status: number | null;
  latency_ms: number | null;
}

export interface LogSearchResponse {
  total: number;
  limit: number;
  offset: number;
  items: LogItem[];
}

export interface IncidentLogsResponse {
  incident_id: number;
  total: number;
  logs: LogItem[];
}

export interface TemplateItem {
  id: number;
  template: string;
  count: number;
  first_seen: string;
  last_seen: string;
  level_hint: string;
  is_new: boolean;
}

export interface TemplateListResponse {
  total: number;
  items: TemplateItem[];
}

export interface MetricsLatestResponse {
  demo_app: Record<string, any> | null;
  copilot_host: Record<string, any> | null;
  db: Record<string, any> | null;
}

export interface MetricsSeriesResponse {
  minutes: number;
  demo_app: Array<Record<string, any>>;
  copilot_host: Array<Record<string, any>>;
  db: Array<Record<string, any>>;
}

export interface ChangeItem {
  id: number;
  ts: string;
  text: string;
}

export interface ChangesResponse {
  minutes: number;
  changes: ChangeItem[];
}

export interface FaultItem {
  name: string;
  active: boolean;
  description: string;
}

export interface FaultsResponse {
  faults: FaultItem[];
}

export interface SettingsData {
  min_threshold: number;
  rca_min_severity: string;
  llm_mode: string;
  window_seconds: number;
  quiet_windows: number;
  open_min_anomalous: number;
  model?: string;
  warmup_windows?: number;
  volume_cap?: number;
  merge_gap_seconds?: number;
}

export interface SettingsResponse {
  settings: SettingsData;
}

export interface EvalStatusResponse {
  running: boolean;
  mode: string | null;
  progress: string | null;
  latest_run_id: number | null;
}

export interface EvalLatestResponse {
  status: string;
  run_id: number | null;
  created_at: string | null;
  report: any | null;
}

export interface WSEvent<T = any> {
  type: string;
  ts: string;
  data: T;
}
