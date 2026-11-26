# Phase 8: Metrics and Changes REST endpoints: latest metrics, time series, recent changes
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Query

from app.api.schemas import (
    ChangeItem,
    ChangesResponse,
    MetricsLatestResponse,
    MetricsSeriesResponse,
)
from app.db import fetch_all, get_latest_db_sample, get_latest_metrics_sample

router = APIRouter(tags=["metrics"])


def _iso_ts(s: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not s:
        return None
    res = dict(s)
    if hasattr(res.get("ts"), "isoformat"):
        res["ts"] = res["ts"].isoformat()
    return res


@router.get("/metrics/latest", response_model=MetricsLatestResponse)
async def get_metrics_latest():
    """Retrieve the latest demo_app, copilot_host, and database metrics samples."""
    from app import main

    if main.sampler and main.sampler.latest_demo_sample:
        return MetricsLatestResponse(
            demo_app=_iso_ts(main.sampler.latest_demo_sample),
            copilot_host=_iso_ts(main.sampler.latest_host_sample),
            db=_iso_ts(main.sampler.latest_db_sample),
        )

    # Fallback to DB
    demo = get_latest_metrics_sample("demo_app")
    host = get_latest_metrics_sample("copilot_host")
    db_s = get_latest_db_sample()

    return MetricsLatestResponse(
        demo_app=_iso_ts(demo),
        copilot_host=_iso_ts(host),
        db=_iso_ts(db_s),
    )


@router.get("/metrics/series", response_model=MetricsSeriesResponse)
async def get_metrics_series(minutes: int = Query(default=30, ge=1, le=1440)):
    """Retrieve metrics time series for demo_app, copilot_host, and database."""
    rows_demo = fetch_all(
        """
        SELECT ts, cpu_pct, mem_rss_mb, threads, extra
        FROM metrics_samples
        WHERE source = 'demo_app'
          AND ts >= now() - (%s || ' minutes')::interval
        ORDER BY ts ASC;
        """,
        (minutes,),
    )
    demo_app = [
        {
            "ts": r[0].isoformat() if r[0] else "",
            "cpu_percent": float(r[1]) if r[1] is not None else 0.0,
            "memory_rss_mb": float(r[2]) if r[2] is not None else 0.0,
            "active_threads": int(r[3]) if r[3] is not None else 0,
            "requests_per_second": float(r[4].get("requests_per_second", 0.0)) if isinstance(r[4], dict) else 0.0,
            "p95_latency_ms": float(r[4].get("p95_latency_ms", 0.0)) if isinstance(r[4], dict) else 0.0,
            "error_rate_5xx": float(r[4].get("error_rate_5xx", 0.0)) if isinstance(r[4], dict) else 0.0,
        }
        for r in rows_demo
    ]

    rows_host = fetch_all(
        """
        SELECT ts, cpu_pct, mem_pct, load1
        FROM metrics_samples
        WHERE source = 'copilot_host'
          AND ts >= now() - (%s || ' minutes')::interval
        ORDER BY ts ASC;
        """,
        (minutes,),
    )
    copilot_host = [
        {
            "ts": r[0].isoformat() if r[0] else "",
            "cpu_percent": float(r[1]) if r[1] is not None else 0.0,
            "memory_percent": float(r[2]) if r[2] is not None else 0.0,
            "load_avg_1m": float(r[3]) if r[3] is not None else 0.0,
        }
        for r in rows_host
    ]

    rows_db = fetch_all(
        """
        SELECT ts, active, idle_in_tx, waiting_locks, longest_query_s
        FROM db_samples
        WHERE ts >= now() - (%s || ' minutes')::interval
        ORDER BY ts ASC;
        """,
        (minutes,),
    )
    db = [
        {
            "ts": r[0].isoformat() if r[0] else "",
            "active_connections": int(r[1]) if r[1] is not None else 0,
            "idle_in_transaction": int(r[2]) if r[2] is not None else 0,
            "waiting_locks": int(r[3]) if r[3] is not None else 0,
            "longest_query_seconds": float(r[4]) if r[4] is not None else 0.0,
        }
        for r in rows_db
    ]

    return MetricsSeriesResponse(
        minutes=minutes,
        demo_app=demo_app,
        copilot_host=copilot_host,
        db=db,
    )


@router.get("/changes", response_model=ChangesResponse)
async def get_changes(minutes: int = Query(default=120, ge=1, le=1440)):
    """Retrieve recorded environment changes and deployment events."""
    rows = fetch_all(
        """
        SELECT id, ts, text
        FROM changes
        WHERE ts >= now() - (%s || ' minutes')::interval
        ORDER BY ts DESC;
        """,
        (minutes,),
    )
    changes = [
        ChangeItem(
            id=r[0],
            ts=r[1].isoformat() if r[1] else "",
            text=str(r[2]),
        )
        for r in rows
    ]
    return ChangesResponse(minutes=minutes, changes=changes)
