# Phase 3: Environment variables and runtime-mutable settings
import os
from typing import Any, Dict


# Database connection
DATABASE_URL: str = os.environ.get(
    "DATABASE_URL",
    "postgresql://copilot:copilot@localhost:5433/copilot",
)
TEST_DATABASE_URL: str = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql://copilot:copilot@localhost:5433/copilot",
)

# File paths
LOG_FILE: str = os.environ.get("LOG_FILE", "/logs/app.log")
CHANGES_FILE: str = os.environ.get("CHANGES_FILE", "/logs/changes.log")
DRAIN3_STATE_PATH: str = os.environ.get("DRAIN3_STATE_PATH", "/data/drain3_state.bin")

# Ingestion settings
INGEST_FROM_START: bool = os.environ.get("INGEST_FROM_START", "false").lower() in ("true", "1", "yes")

# External endpoints
DEMO_APP_URL: str = os.environ.get("DEMO_APP_URL", "http://demo_app:8001")

# LLM configuration & pricing
LLM_MODE: str = os.environ.get("LLM_MODE", "mock")
ANTHROPIC_API_KEY: str = os.environ.get("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL: str = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
INPUT_TOKEN_PRICE_USD: float = float(os.environ.get("INPUT_TOKEN_PRICE_USD", "0.000003"))
OUTPUT_TOKEN_PRICE_USD: float = float(os.environ.get("OUTPUT_TOKEN_PRICE_USD", "0.000015"))

# Anomaly detection & pipeline settings
WINDOW_SECONDS: int = int(os.environ.get("WINDOW_SECONDS", "10"))
WARMUP_WINDOWS: int = int(os.environ.get("WARMUP_WINDOWS", "24"))
MIN_THRESHOLD: float = float(os.environ.get("MIN_THRESHOLD", "0.65"))
VOLUME_CAP: int = int(os.environ.get("VOLUME_CAP", "200"))
MAX_FAULT_SECONDS: int = int(os.environ.get("MAX_FAULT_SECONDS", "300"))

# Incident manager settings
OPEN_MIN_ANOMALOUS: int = int(os.environ.get("OPEN_MIN_ANOMALOUS", "2"))
MERGE_GAP_SECONDS: int = int(os.environ.get("MERGE_GAP_SECONDS", "60"))
QUIET_WINDOWS: int = int(os.environ.get("QUIET_WINDOWS", "6"))
RCA_MIN_SEVERITY: str = os.environ.get("RCA_MIN_SEVERITY", "medium")


class RuntimeSettings:
    """Runtime mutable settings editable via Settings API."""

    def __init__(self):
        self.min_threshold: float = MIN_THRESHOLD
        self.llm_mode: str = LLM_MODE
        self.model: str = ANTHROPIC_MODEL
        self.window_seconds: int = WINDOW_SECONDS
        self.warmup_windows: int = WARMUP_WINDOWS
        self.volume_cap: int = VOLUME_CAP
        self.open_min_anomalous: int = OPEN_MIN_ANOMALOUS
        self.merge_gap_seconds: int = MERGE_GAP_SECONDS
        self.quiet_windows: int = QUIET_WINDOWS
        self.rca_min_severity: str = RCA_MIN_SEVERITY

    def update(self, **kwargs: Any) -> Dict[str, Any]:
        for k, v in kwargs.items():
            if hasattr(self, k) and v is not None:
                setattr(self, k, v)
        return self.to_dict()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "min_threshold": self.min_threshold,
            "llm_mode": self.llm_mode,
            "model": self.model,
            "window_seconds": self.window_seconds,
            "warmup_windows": self.warmup_windows,
            "volume_cap": self.volume_cap,
            "open_min_anomalous": self.open_min_anomalous,
            "merge_gap_seconds": self.merge_gap_seconds,
            "quiet_windows": self.quiet_windows,
            "rca_min_severity": self.rca_min_severity,
        }


settings = RuntimeSettings()
