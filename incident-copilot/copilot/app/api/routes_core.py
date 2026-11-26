# Phase 8: Core REST endpoints: health, stats, savings, scores, settings, reset
from datetime import datetime, timezone
import math
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from app.api.schemas import (
    DetectorResetResponse,
    DetectorStats,
    HealthResponse,
    LevelCounts,
    MinuteLogCount,
    SavingsResponse,
    ScoresResponse,
    ScoreItem,
    SettingsData,
    SettingsPatchRequest,
    SettingsResponse,
    SettingsUpdateResponse,
    StatsResponse,
)
from app.config import INPUT_TOKEN_PRICE_USD, OUTPUT_TOKEN_PRICE_USD, settings
from app.db import execute, fetch_all, fetch_one, get_counter
from app.events import publish

router = APIRouter(tags=["core"])


def _get_health_dict() -> Dict[str, Any]:
    from app import main

    db_ok = False
    try:
        row = fetch_one("SELECT 1;")
        db_ok = (row is not None and row[0] == 1)
    except Exception:
        db_ok = False

    collector_stats = {
        "lines_seen": 0,
        "last_line_ts": None,
        "lag_seconds": 0.0,
        "parse_errors": 0,
        "running": False,
    }
    if main.collector:
        stats = main.collector.get_stats()
        if hasattr(stats, "model_dump"):
            s_dict = stats.model_dump()
        elif hasattr(stats, "__dict__"):
            s_dict = stats.__dict__
        elif isinstance(stats, dict):
            s_dict = stats
        else:
            s_dict = {}

        last_ts = s_dict.get("last_line_ts")
        if hasattr(last_ts, "isoformat"):
            last_ts = last_ts.isoformat()

        collector_stats = {
            "lines_seen": int(s_dict.get("lines_seen", 0)),
            "last_line_ts": str(last_ts) if last_ts else None,
            "lag_seconds": float(s_dict.get("lag_seconds", 0.0)),
            "parse_errors": int(s_dict.get("parse_errors", 0)),
            "running": bool(s_dict.get("running", False)),
        }

    detector_stats = {
        "state": "warming_up",
        "warmup_progress": 0.0,
        "windows_scored": 0,
    }
    if main.detector:
        detector_stats = {
            "state": main.detector.state,
            "warmup_progress": main.detector.warmup_progress,
            "windows_scored": main.detector.windows_scored,
        }

    sampler_stats = {
        "running": False,
        "sampling_cycles": 0,
        "samples_collected": 0,
        "records_persisted": 0,
        "last_sample_ts": None,
    }
    if main.sampler:
        if hasattr(main.sampler, "get_stats"):
            sampler_stats = main.sampler.get_stats()
        else:
            last_s_ts = None
            if main.sampler.latest_demo_sample:
                ts_val = main.sampler.latest_demo_sample.get("ts")
                if hasattr(ts_val, "isoformat"):
                    last_s_ts = ts_val.isoformat()
                elif ts_val:
                    last_s_ts = str(ts_val)
            sampler_stats = {
                "running": bool(main.sampler.running),
                "sampling_cycles": int(main.sampler.sampling_cycles),
                "samples_collected": int(main.sampler.samples_collected),
                "records_persisted": int(main.sampler.records_persisted),
                "last_sample_ts": last_s_ts,
            }

    ok = db_ok and collector_stats.get("running", False)

    return {
        "ok": ok,
        "db": db_ok,
        "collector": collector_stats,
        "detector": detector_stats,
        "sampler": sampler_stats,
        "llm_mode": settings.llm_mode,
        "version": "1.0.0",
    }


@router.get("/health", response_model=HealthResponse)
async def get_health():
    """System health check endpoint reporting DB, collector, detector, and sampler status."""
    return _get_health_dict()


@router.get("/stats", response_model=StatsResponse)
async def get_stats(minutes: int = Query(default=30, ge=1, le=1440)):
    """Log counts per window/minute by level, current anomaly score, and threshold."""
    from app import main

    logs_processed = get_counter("logs_processed")
    windows_scored = get_counter("windows_scored")

    current_score = None
    threshold = None
    if main.detector:
        if hasattr(main.detector, "calculate_adaptive_threshold"):
            threshold = main.detector.calculate_adaptive_threshold()
        elif hasattr(main.detector, "current_threshold"):
            threshold = main.detector.current_threshold
        elif hasattr(main.detector, "min_threshold"):
            threshold = main.detector.min_threshold
        current_score = getattr(main.detector, "last_score", None)

    # If current_score not on detector, fetch latest from DB
    if current_score is None:
        row_score = fetch_one("SELECT score, threshold FROM window_scores ORDER BY ts DESC LIMIT 1;")
        if row_score:
            current_score = float(row_score[0])
            if threshold is None:
                threshold = float(row_score[1])

    # Aggregated level counts
    level_rows = fetch_all(
        "SELECT level, count(*) FROM logs WHERE ts >= now() - (%s || ' minutes')::interval GROUP BY level;",
        (minutes,),
    )
    counts_by_level = {"INFO": 0, "WARNING": 0, "ERROR": 0, "CRITICAL": 0}
    for r in level_rows:
        lvl = str(r[0]).upper()
        if lvl in counts_by_level:
            counts_by_level[lvl] = int(r[1])

    # Per minute breakdown
    min_rows = fetch_all(
        """
        SELECT date_trunc('minute', ts) as min_ts, level, count(*)
        FROM logs
        WHERE ts >= now() - (%s || ' minutes')::interval
        GROUP BY min_ts, level
        ORDER BY min_ts ASC;
        """,
        (minutes,),
    )
    minutes_dict: Dict[str, Dict[str, Any]] = {}
    for r in min_rows:
        iso_m = r[0].isoformat() if r[0] else ""
        lvl = str(r[1]).upper()
        cnt = int(r[2])
        if iso_m not in minutes_dict:
            minutes_dict[iso_m] = {
                "minute": iso_m,
                "total": 0,
                "by_level": {"INFO": 0, "WARNING": 0, "ERROR": 0, "CRITICAL": 0},
            }
        minutes_dict[iso_m]["total"] += cnt
        if lvl in minutes_dict[iso_m]["by_level"]:
            minutes_dict[iso_m]["by_level"][lvl] = cnt

    return {
        "minutes": minutes,
        "window_seconds": settings.window_seconds,
        "counts_by_level": counts_by_level,
        "log_counts_per_minute": list(minutes_dict.values()),
        "current_score": current_score,
        "threshold": threshold,
        "logs_processed": logs_processed,
        "windows_scored": windows_scored,
    }


@router.get("/savings", response_model=SavingsResponse)
async def get_savings():
    """Retrieve cost savings and LLM call counters (Section 8.7)."""
    logs_processed = get_counter("logs_processed")
    windows_scored = get_counter("windows_scored")
    incidents_opened = get_counter("incidents_opened")

    row_llm_calls = fetch_one("SELECT count(*) FROM llm_usage WHERE mode IN ('live', 'cached');")
    llm_calls = int(row_llm_calls[0]) if row_llm_calls else 0
    execute("UPDATE app_counters SET value = %s WHERE key = 'llm_calls';", (llm_calls,))

    row_analyzed = fetch_one("SELECT count(*) FROM incidents WHERE rca_status = 'done';")
    incidents_analyzed = int(row_analyzed[0]) if row_analyzed else 0

    row_skipped = fetch_one("SELECT count(*) FROM incidents WHERE rca_status = 'skipped';")
    incidents_skipped = int(row_skipped[0]) if row_skipped else 0

    row_usage = fetch_one(
        "SELECT COALESCE(SUM(tokens_in), 0), COALESCE(SUM(tokens_out), 0), COALESCE(SUM(est_cost_usd), 0.0) FROM llm_usage;"
    )
    tokens_in = int(row_usage[0]) if row_usage else 0
    tokens_out = int(row_usage[1]) if row_usage else 0
    est_cost_usd = round(float(row_usage[2]), 5) if row_usage else 0.0

    naive_llm_calls = logs_processed
    naive_batched_calls = math.ceil(logs_processed / 20.0) if logs_processed > 0 else 0

    if naive_llm_calls > 0:
        reduction_vs_per_log_pct = round(max(0.0, (1.0 - (llm_calls / naive_llm_calls)) * 100.0), 2)
    else:
        reduction_vs_per_log_pct = 0.0

    est_naive_cost_usd = round(
        logs_processed * (150 * INPUT_TOKEN_PRICE_USD + 100 * OUTPUT_TOKEN_PRICE_USD),
        5,
    )

    return {
        "logs_processed": logs_processed,
        "llm_calls": llm_calls,
        "windows_scored": windows_scored,
        "incidents_opened": incidents_opened,
        "incidents_analyzed": incidents_analyzed,
        "incidents_skipped": incidents_skipped,
        "naive_llm_calls": naive_llm_calls,
        "naive_batched_calls": naive_batched_calls,
        "reduction_vs_per_log_pct": reduction_vs_per_log_pct,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "est_cost_usd": est_cost_usd,
        "est_naive_cost_usd": est_naive_cost_usd,
    }


@router.get("/scores", response_model=ScoresResponse)
async def get_scores(minutes: int = Query(default=30, ge=1, le=1440)):
    """List historical anomaly scores and feature contributions for the specified minutes."""
    rows = fetch_all(
        """
        SELECT ts, (ts + interval '10 seconds') as window_end, score, threshold, is_anomaly, features, log_count, error_count
        FROM window_scores
        WHERE ts >= now() - (%s || ' minutes')::interval
        ORDER BY ts ASC;
        """,
        (minutes,),
    )
    scores = [
        ScoreItem(
            id=idx + 1,
            ts=r[0].isoformat() if r[0] else "",
            window_start=r[0].isoformat() if r[0] else "",
            window_end=r[1].isoformat() if r[1] else "",
            score=float(r[2]),
            threshold=float(r[3]),
            is_anomaly=bool(r[4]),
            components=r[5] if isinstance(r[5], dict) else {},
            logs_count=int(r[6] or 0),
            error_count=int(r[7] or 0),
        )
        for idx, r in enumerate(rows)
    ]
    return ScoresResponse(minutes=minutes, scores=scores)


@router.get("/settings", response_model=SettingsResponse)
async def get_settings():
    """Retrieve current runtime-configurable settings."""
    return SettingsResponse(settings=SettingsData(**settings.to_dict()))


@router.patch("/settings", response_model=SettingsUpdateResponse)
@router.post("/settings", response_model=SettingsUpdateResponse)
async def update_settings(payload: Dict[str, Any]):
    """Update runtime-configurable settings with validation."""
    from app import main

    if "window_seconds" in payload:
        raise HTTPException(
            status_code=400,
            detail="Setting 'window_seconds' is read-only and cannot be modified at runtime.",
        )

    if "min_threshold" in payload:
        val = float(payload["min_threshold"])
        if val < 0.1 or val > 1.0:
            raise HTTPException(
                status_code=400,
                detail="min_threshold must be between 0.1 and 1.0",
            )

    if "rca_min_severity" in payload:
        sev = str(payload["rca_min_severity"]).lower()
        if sev not in ("low", "medium", "high", "critical"):
            raise HTTPException(
                status_code=400,
                detail="rca_min_severity must be one of: low, medium, high, critical",
            )

    if "llm_mode" in payload:
        mode = str(payload["llm_mode"]).lower()
        if mode not in ("mock", "cached", "live"):
            raise HTTPException(
                status_code=400,
                detail="llm_mode must be one of: mock, cached, live",
            )

    if "quiet_windows" in payload:
        if int(payload["quiet_windows"]) < 1:
            raise HTTPException(
                status_code=400,
                detail="quiet_windows must be at least 1",
            )

    if "open_min_anomalous" in payload:
        if int(payload["open_min_anomalous"]) < 1:
            raise HTTPException(
                status_code=400,
                detail="open_min_anomalous must be at least 1",
            )

    settings.update(**payload)

    # Sync detector threshold if changed
    if "min_threshold" in payload and main.detector:
        main.detector.min_threshold = settings.min_threshold
        publish("detector_state", {"min_threshold": settings.min_threshold, "state": main.detector.state})

    return SettingsUpdateResponse(status="updated", settings=SettingsData(**settings.to_dict()))


@router.post("/detector/reset", response_model=DetectorResetResponse)
async def reset_detector():
    """Restart detector warm-up and clear baseline window memory."""
    from app import main

    if not main.detector:
        from app.pipeline.detector import AnomalyDetector
        from app.pipeline.baseline import BaselineTracker
        bt = BaselineTracker()
        bt.load_from_db()
        main.detector = AnomalyDetector(
            warmup_windows=settings.warmup_windows,
            min_threshold=settings.min_threshold,
            baseline_tracker=bt,
        )

    main.detector.reset()
    if main.incident_manager:
        main.incident_manager.reset()

    publish(
        "detector_state",
        {
            "state": main.detector.state,
            "warmup_progress": main.detector.warmup_progress,
            "windows_scored": main.detector.windows_scored,
        },
    )

    return DetectorResetResponse(
        status="reset",
        detector=DetectorStats(
            state=main.detector.state,
            warmup_progress=main.detector.warmup_progress,
            windows_scored=main.detector.windows_scored,
        ),
    )
