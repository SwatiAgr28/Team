# Phase 8: Pydantic response and request models for all REST endpoints
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# Standard Error Model
class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


# Health & Stats
class CollectorStats(BaseModel):
    lines_seen: int
    last_line_ts: Optional[str] = None
    lag_seconds: float
    parse_errors: int
    running: bool


class DetectorStats(BaseModel):
    state: str
    warmup_progress: float
    windows_scored: int


class SamplerStats(BaseModel):
    running: bool
    sampling_cycles: int
    samples_collected: int
    records_persisted: int
    last_sample_ts: Optional[str] = None


class HealthResponse(BaseModel):
    ok: bool
    db: bool
    collector: CollectorStats
    detector: DetectorStats
    sampler: SamplerStats
    llm_mode: str
    version: str


class LevelCounts(BaseModel):
    INFO: int = 0
    WARNING: int = 0
    ERROR: int = 0
    CRITICAL: int = 0


class MinuteLogCount(BaseModel):
    minute: str
    total: int
    by_level: LevelCounts


class StatsResponse(BaseModel):
    minutes: int
    window_seconds: int
    counts_by_level: LevelCounts
    log_counts_per_minute: List[MinuteLogCount]
    current_score: Optional[float] = None
    threshold: Optional[float] = None
    logs_processed: int
    windows_scored: int


class SavingsResponse(BaseModel):
    logs_processed: int
    llm_calls: int
    windows_scored: int
    incidents_opened: int
    incidents_analyzed: int
    incidents_skipped: int
    naive_llm_calls: int
    naive_batched_calls: int
    reduction_vs_per_log_pct: float
    tokens_in: int
    tokens_out: int
    est_cost_usd: float
    est_naive_cost_usd: float


# Window Scores
class ScoreItem(BaseModel):
    id: int
    ts: str
    window_start: str
    window_end: str
    score: float
    threshold: float
    is_anomaly: bool
    components: Dict[str, float]
    logs_count: int
    error_count: int


class ScoresResponse(BaseModel):
    minutes: int
    scores: List[ScoreItem]


# Incidents
class IncidentItem(BaseModel):
    id: int
    started_at: str
    ended_at: Optional[str] = None
    status: str
    severity: str
    peak_score: float
    anomalous_windows: int
    error_count: int
    title: str
    rca_status: str
    rca_mode: Optional[str] = None
    rca_model: Optional[str] = None
    tokens_in: int
    tokens_out: int
    est_cost_usd: float
    summary: Optional[Dict[str, Any]] = None


class IncidentListResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: List[IncidentItem]


class IncidentDetailResponse(IncidentItem):
    rca: Optional[Dict[str, Any]] = None
    windows: List[Dict[str, Any]] = []


class IncidentStepItem(BaseModel):
    id: int
    incident_id: int
    idx: int
    kind: str
    tool: Optional[str] = None
    input: Optional[Any] = None
    output_summary: Optional[str] = None
    ts: Optional[str] = None


class IncidentMetricsResponse(BaseModel):
    incident_id: int
    window_start: str
    window_end: str
    demo_app: List[Dict[str, Any]]
    copilot_host: List[Dict[str, Any]]
    db: List[Dict[str, Any]]
    tcp: Dict[str, Any]


class IncidentLogsResponse(BaseModel):
    incident_id: int
    total: int
    logs: List[Dict[str, Any]]


class IncidentResolveResponse(BaseModel):
    status: str
    incident: IncidentItem


# Logs & Templates
class LogItem(BaseModel):
    id: int
    ts: str
    level: str
    service: str
    message: str
    template_id: int
    method: Optional[str] = None
    path: Optional[str] = None
    status: Optional[int] = None
    latency_ms: Optional[int] = None


class LogSearchResponse(BaseModel):
    total: int
    limit: int
    offset: int
    items: List[LogItem]


class TemplateItem(BaseModel):
    id: int
    template: str
    count: int
    first_seen: str
    last_seen: str
    level_hint: str
    is_new: bool


class TemplateListResponse(BaseModel):
    total: int
    items: List[TemplateItem]


# Metrics & Changes
class MetricsLatestResponse(BaseModel):
    demo_app: Optional[Dict[str, Any]] = None
    copilot_host: Optional[Dict[str, Any]] = None
    db: Optional[Dict[str, Any]] = None


class MetricsSeriesResponse(BaseModel):
    minutes: int
    demo_app: List[Dict[str, Any]]
    copilot_host: List[Dict[str, Any]]
    db: List[Dict[str, Any]]


class ChangeItem(BaseModel):
    id: int
    ts: str
    text: str


class ChangesResponse(BaseModel):
    minutes: int
    changes: List[ChangeItem]


# Faults
class FaultItem(BaseModel):
    name: str
    active: bool
    description: str


class FaultsResponse(BaseModel):
    faults: List[FaultItem]


class FaultToggleResponse(BaseModel):
    name: str
    active: bool
    message: Optional[str] = None


# Settings
class SettingsData(BaseModel):
    min_threshold: float
    rca_min_severity: str
    llm_mode: str
    window_seconds: int
    quiet_windows: int
    open_min_anomalous: int
    model: Optional[str] = None
    warmup_windows: Optional[int] = None
    volume_cap: Optional[int] = None
    merge_gap_seconds: Optional[int] = None


class SettingsResponse(BaseModel):
    settings: SettingsData


class SettingsUpdateResponse(BaseModel):
    status: str
    settings: SettingsData


class SettingsPatchRequest(BaseModel):
    min_threshold: Optional[float] = None
    rca_min_severity: Optional[str] = None
    llm_mode: Optional[str] = None
    quiet_windows: Optional[int] = None
    open_min_anomalous: Optional[int] = None
    model: Optional[str] = None
    warmup_windows: Optional[int] = None
    volume_cap: Optional[int] = None
    merge_gap_seconds: Optional[int] = None


class DetectorResetResponse(BaseModel):
    status: str
    detector: DetectorStats


# Evaluation
class EvalRunRequest(BaseModel):
    mode: str = Field(default="quick", pattern="^(quick|standard|full)$")


class EvalRunStartResponse(BaseModel):
    status: str
    mode: str
    message: str


class EvalStatusResponse(BaseModel):
    running: bool
    mode: Optional[str] = None
    progress: Optional[str] = None
    latest_run_id: Optional[int] = None


class EvalLatestResponse(BaseModel):
    status: str
    run_id: Optional[int] = None
    created_at: Optional[str] = None
    report: Optional[Dict[str, Any]] = None
