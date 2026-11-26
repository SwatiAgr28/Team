# Phase 3: Pydantic schemas and models
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ParsedLog(BaseModel):
    """Normalized structured log representation after parsing and Drain3 clustering."""

    raw_line: str
    ts: datetime
    level: str
    service: str
    message: str
    template_id: int
    template: str
    is_new_template: bool
    method: Optional[str] = None
    path: Optional[str] = None
    status: Optional[int] = None
    latency_ms: Optional[int] = None


class TemplateRecord(BaseModel):
    """Database representation of a log cluster template."""

    template_id: int
    template: str
    first_seen: datetime
    last_seen: datetime
    count: int = 1
    level_hint: Optional[str] = None


class CollectorStats(BaseModel):
    """Real-time operational statistics of the log and change file tailers."""

    lines_seen: int = 0
    last_line_ts: Optional[datetime] = None
    lag_seconds: float = 0.0
    parse_errors: int = 0
    running: bool = False
    log_file: str = ""
    changes_file: str = ""


class ChangeRecord(BaseModel):
    """Database record for ingested deployment/maintenance events."""

    id: Optional[int] = None
    ts: datetime
    text: str
