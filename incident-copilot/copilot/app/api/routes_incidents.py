# Phase 8: Incidents REST endpoints: list, detail, steps, metrics, logs, analyze, resolve
from datetime import datetime, timezone
import json
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from app.agent.rca import rca_policy_manager
from app.agent.tools import get_incident_overview, get_tcp_stats
from app.api.schemas import (
    IncidentDetailResponse,
    IncidentItem,
    IncidentListResponse,
    IncidentLogsResponse,
    IncidentMetricsResponse,
    IncidentResolveResponse,
    IncidentStepItem,
)
from app.db import execute, fetch_all, fetch_one
from app.events import publish

logger = logging.getLogger("copilot.api.incidents")

router = APIRouter(prefix="/incidents", tags=["incidents"])


def _row_to_incident_item(r: tuple) -> IncidentItem:
    summary_val = r[15]
    if isinstance(summary_val, str):
        try:
            summary_val = json.loads(summary_val)
        except Exception:
            summary_val = {}

    return IncidentItem(
        id=r[0],
        started_at=r[1].isoformat() if r[1] else "",
        ended_at=r[2].isoformat() if r[2] else None,
        status=str(r[3]),
        severity=str(r[4]),
        peak_score=float(r[5] or 0.0),
        anomalous_windows=int(r[6] or 0),
        error_count=int(r[7] or 0),
        title=str(r[8] or ""),
        rca_status=str(r[9] or "none"),
        rca_mode=r[10],
        rca_model=r[11],
        tokens_in=int(r[12] or 0),
        tokens_out=int(r[13] or 0),
        est_cost_usd=float(r[14] or 0.0),
        summary=summary_val,
    )


@router.get("", response_model=IncidentListResponse)
async def list_incidents(
    status: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    """Retrieve paginated list of incidents with optional status and severity filtering."""
    where_clauses = []
    params: List[Any] = []

    if status:
        where_clauses.append("status = %s")
        params.append(status.lower())

    if severity:
        where_clauses.append("severity = %s")
        params.append(severity.lower())

    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    count_sql = f"SELECT count(*) FROM incidents {where_sql};"
    total_row = fetch_one(count_sql, tuple(params))
    total = int(total_row[0]) if total_row else 0

    select_sql = f"""
        SELECT id, started_at, ended_at, status, severity, peak_score, anomalous_windows,
               error_count, title, rca_status, rca_mode, rca_model, tokens_in, tokens_out,
               est_cost_usd, summary
        FROM incidents
        {where_sql}
        ORDER BY id DESC
        LIMIT %s OFFSET %s;
    """
    rows = fetch_all(select_sql, tuple(params + [limit, offset]))
    items = [_row_to_incident_item(r) for r in rows]

    return IncidentListResponse(total=total, limit=limit, offset=offset, items=items)


@router.get("/{incident_id}", response_model=IncidentDetailResponse)
async def get_incident(incident_id: int):
    """Retrieve single incident record including RCA analysis and associated windows."""
    overview = get_incident_overview(incident_id)
    if "error" in overview:
        raise HTTPException(status_code=404, detail=overview["error"])

    row = fetch_one(
        """
        SELECT id, started_at, ended_at, status, severity, peak_score, anomalous_windows,
               error_count, title, rca_status, rca_mode, rca_model, tokens_in, tokens_out,
               est_cost_usd, summary, rca
        FROM incidents
        WHERE id = %s;
        """,
        (incident_id,),
    )
    if not row:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")

    base_item = _row_to_incident_item(row[:16])

    rca_val = row[16]
    if isinstance(rca_val, str):
        try:
            rca_val = json.loads(rca_val)
        except Exception:
            rca_val = None

    windows_rows = fetch_all(
        """
        SELECT ts, (ts + interval '10 seconds') as window_end, score, threshold, is_anomaly, features, log_count, error_count
        FROM window_scores
        WHERE ts BETWEEN %s AND COALESCE(%s, now() + interval '1 minute')
        ORDER BY ts ASC;
        """,
        (row[1], row[2]),
    )
    windows = [
        {
            "window_start": w[0].isoformat() if w[0] else "",
            "window_end": w[1].isoformat() if w[1] else "",
            "score": float(w[2]),
            "threshold": float(w[3]),
            "is_anomaly": bool(w[4]),
            "components": w[5] if isinstance(w[5], dict) else {},
            "logs_count": int(w[6] or 0),
            "error_count": int(w[7] or 0),
        }
        for w in windows_rows
    ]

    return IncidentDetailResponse(
        **base_item.model_dump(),
        rca=rca_val,
        windows=windows,
    )


@router.get("/{incident_id}/steps", response_model=List[IncidentStepItem])
async def get_incident_steps(incident_id: int):
    """Retrieve sequence of RCA investigative steps and tool calls for the incident."""
    row_check = fetch_one("SELECT 1 FROM incidents WHERE id = %s;", (incident_id,))
    if not row_check:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")

    rows = fetch_all(
        """
        SELECT id, incident_id, idx, kind, tool, input, output_summary, ts
        FROM rca_steps
        WHERE incident_id = %s
        ORDER BY idx ASC;
        """,
        (incident_id,),
    )
    return [
        IncidentStepItem(
            id=r[0],
            incident_id=r[1],
            idx=r[2],
            kind=str(r[3]),
            tool=r[4],
            input=r[5],
            output_summary=r[6],
            ts=r[7].isoformat() if r[7] else None,
        )
        for r in rows
    ]


@router.get("/{incident_id}/metrics", response_model=IncidentMetricsResponse)
async def get_incident_metrics(incident_id: int):
    """Retrieve system, db, and tcp metrics spanning -5 min before incident to end."""
    row = fetch_one("SELECT started_at, ended_at FROM incidents WHERE id = %s;", (incident_id,))
    if not row:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")

    start_ts = row[0]
    end_ts = row[1]

    # Metrics range: start - 5 min to end + 1 min (or now() + 1 min)
    rows_demo = fetch_all(
        """
        SELECT ts, cpu_pct, mem_rss_mb, threads, extra
        FROM metrics_samples
        WHERE source = 'demo_app'
          AND ts BETWEEN (%s - interval '5 minutes') AND (COALESCE(%s, now()) + interval '1 minute')
        ORDER BY ts ASC;
        """,
        (start_ts, end_ts),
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
          AND ts BETWEEN (%s - interval '5 minutes') AND (COALESCE(%s, now()) + interval '1 minute')
        ORDER BY ts ASC;
        """,
        (start_ts, end_ts),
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
        WHERE ts BETWEEN (%s - interval '5 minutes') AND (COALESCE(%s, now()) + interval '1 minute')
        ORDER BY ts ASC;
        """,
        (start_ts, end_ts),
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

    tcp_stats = get_tcp_stats(incident_id)

    return IncidentMetricsResponse(
        incident_id=incident_id,
        window_start=(start_ts.isoformat() if start_ts else ""),
        window_end=(end_ts.isoformat() if end_ts else ""),
        demo_app=demo_app,
        copilot_host=copilot_host,
        db=db,
        tcp=tcp_stats,
    )


@router.get("/{incident_id}/logs", response_model=IncidentLogsResponse)
async def get_incident_logs(
    incident_id: int,
    level: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
):
    """Retrieve raw logs captured inside the incident window."""
    row = fetch_one("SELECT started_at, ended_at FROM incidents WHERE id = %s;", (incident_id,))
    if not row:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")

    start_ts = row[0]
    end_ts = row[1]

    where_clauses = ["ts >= %s", "ts <= COALESCE(%s, now() + interval '1 minute')"]
    params: List[Any] = [start_ts, end_ts]

    if level:
        where_clauses.append("level = %s")
        params.append(level.upper())

    where_sql = "WHERE " + " AND ".join(where_clauses)
    sql = f"""
        SELECT id, ts, level, service, message, template_id, method, path, status, latency_ms
        FROM logs
        {where_sql}
        ORDER BY ts ASC
        LIMIT %s;
    """
    rows = fetch_all(sql, tuple(params + [limit]))
    logs = [
        {
            "id": r[0],
            "ts": r[1].isoformat() if r[1] else "",
            "level": str(r[2]),
            "service": str(r[3]),
            "message": str(r[4]),
            "template_id": int(r[5]),
            "method": r[6],
            "path": r[7],
            "status": r[8],
            "latency_ms": r[9],
        }
        for r in rows
    ]

    return IncidentLogsResponse(incident_id=incident_id, total=len(logs), logs=logs)


@router.post("/{incident_id}/analyze", status_code=202)
async def analyze_incident_endpoint(incident_id: int):
    """Manually trigger Root Cause Analysis on an incident."""
    row = fetch_one("SELECT id, severity, rca_status FROM incidents WHERE id = %s;", (incident_id,))
    if not row:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")

    sev = row[1]
    can, reason = rca_policy_manager.can_trigger(incident_id, sev, 3, row[2], is_manual=True)
    if not can:
        raise HTTPException(status_code=429, detail=f"Cannot analyze incident: {reason}")

    result = rca_policy_manager.trigger_rca(incident_id, sev, is_manual=True)
    if not result:
        raise HTTPException(status_code=500, detail="RCA execution failed")

    return {
        "status": "done",
        "incident_id": incident_id,
        "rca": result.model_dump(),
    }


@router.post("/{incident_id}/resolve", response_model=IncidentResolveResponse)
async def resolve_incident_endpoint(incident_id: int):
    """Manually resolve an open incident."""
    row = fetch_one("SELECT id, status, rca_status FROM incidents WHERE id = %s;", (incident_id,))
    if not row:
        raise HTTPException(status_code=404, detail=f"Incident {incident_id} not found")

    if row[1] == "resolved":
        raise HTTPException(status_code=400, detail=f"Incident {incident_id} is already resolved")

    now = datetime.now(timezone.utc)
    execute(
        """
        UPDATE incidents
        SET status = 'resolved',
            ended_at = %s,
            rca_status = CASE WHEN rca_status = 'none' THEN 'skipped' ELSE rca_status END
        WHERE id = %s;
        """,
        (now, incident_id),
    )

    updated_row = fetch_one(
        """
        SELECT id, started_at, ended_at, status, severity, peak_score, anomalous_windows,
               error_count, title, rca_status, rca_mode, rca_model, tokens_in, tokens_out,
               est_cost_usd, summary
        FROM incidents
        WHERE id = %s;
        """,
        (incident_id,),
    )
    incident_item = _row_to_incident_item(updated_row)

    # Synchronize in-memory incident manager if running
    try:
        import app.main as main_mod
        if getattr(main_mod, "incident_manager", None) is not None:
            main_mod.incident_manager.force_resolve_active(incident_id, now)
    except Exception as e:
        logger.debug("Failed to force resolve active in incident manager: %s", e)

    # Publish incident_closed WebSocket event
    publish(
        "incident_closed",
        {
            "incident_id": incident_id,
            "title": incident_item.title,
            "status": "resolved",
            "ended_at": incident_item.ended_at,
            "duration_seconds": int((now - updated_row[1]).total_seconds()) if updated_row[1] else 0,
        },
    )

    return IncidentResolveResponse(status="resolved", incident=incident_item)
