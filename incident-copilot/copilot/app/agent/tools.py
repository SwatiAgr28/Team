# Phase 7: Evidence investigation tools (Section 9.3)
from datetime import datetime, timezone
import json
import logging
from typing import Any, Callable, Dict, List, Optional
from app.agent.schema import RootCauseResult
from app.db import fetch_all, fetch_one, get_pool

logger = logging.getLogger("copilot.agent.tools")

MAX_OUTPUT_BYTES = 2048


def _truncate_output(data: Any) -> str:
    """Serialize tool output to JSON and truncate to <= 2 KB."""
    if isinstance(data, str):
        text = data
    else:
        try:
            text = json.dumps(data, default=str)
        except Exception:
            text = str(data)
    if len(text.encode("utf-8")) > MAX_OUTPUT_BYTES:
        text = text[:MAX_OUTPUT_BYTES - 15] + "... [truncated]"
    return text


def _get_incident_times(incident_id: int):
    """Retrieve incident start and end timestamps."""
    row = fetch_one("SELECT started_at, ended_at FROM incidents WHERE id = %s;", (incident_id,))
    if not row:
        raise ValueError(f"Incident {incident_id} not found")
    started_at = row[0]
    ended_at = row[1] or datetime.now(timezone.utc)
    return started_at, ended_at


def get_incident_overview(incident_id: int) -> Dict[str, Any]:
    """Retrieve incident status, severity, peak score, duration, and summary signals."""
    row = fetch_one(
        """
        SELECT id, started_at, ended_at, status, severity, peak_score,
               anomalous_windows, error_count, title, summary
        FROM incidents
        WHERE id = %s;
        """,
        (incident_id,),
    )
    if not row:
        return {"error": f"Incident {incident_id} not found"}

    return {
        "id": row[0],
        "started_at": row[1].isoformat() if row[1] else None,
        "ended_at": row[2].isoformat() if row[2] else None,
        "status": row[3],
        "severity": row[4],
        "peak_score": round(row[5], 4) if row[5] is not None else 0.0,
        "anomalous_windows": row[6],
        "error_count": row[7],
        "title": row[8],
        "summary": row[9] or {},
    }


def get_log_samples(
    incident_id: int,
    level: Optional[str] = None,
    template_id: Optional[int] = None,
    limit: int = 20,
) -> List[Dict[str, Any]]:
    """Retrieve sample log messages during the incident window."""
    started_at, ended_at = _get_incident_times(incident_id)
    limit = max(1, min(int(limit), 20))

    query = """
        SELECT ts, level, service, message, template_id, status, latency_ms
        FROM logs
        WHERE ts >= %s AND ts <= %s
    """
    params: List[Any] = [started_at, ended_at]

    if level:
        query += " AND level = %s"
        params.append(level.upper())
    if template_id is not None:
        query += " AND template_id = %s"
        params.append(int(template_id))

    query += " ORDER BY ts DESC LIMIT %s;"
    params.append(limit)

    rows = fetch_all(query, tuple(params))
    return [
        {
            "ts": r[0].isoformat() if r[0] else None,
            "level": r[1],
            "service": r[2],
            "message": r[3],
            "template_id": r[4],
            "status": r[5],
            "latency_ms": r[6],
        }
        for r in rows
    ]


def get_template_trends(incident_id: int, top_n: int = 10) -> List[Dict[str, Any]]:
    """Retrieve log templates observed during the incident with baseline comparisons."""
    started_at, ended_at = _get_incident_times(incident_id)
    top_n = max(1, min(int(top_n), 10))

    query = """
        SELECT l.template_id, t.template, t.first_seen, tb.mean_per_window, count(*) AS observed_count
        FROM logs l
        LEFT JOIN templates t ON l.template_id = t.template_id
        LEFT JOIN template_baselines tb ON l.template_id = tb.template_id
        WHERE l.ts >= %s AND l.ts <= %s
        GROUP BY l.template_id, t.template, t.first_seen, tb.mean_per_window
        ORDER BY observed_count DESC
        LIMIT %s;
    """
    rows = fetch_all(query, (started_at, ended_at, top_n))

    results = []
    for r in rows:
        t_id, t_text, first_seen, baseline_mean, observed_count = r
        first_seen_dt = first_seen if isinstance(first_seen, datetime) else None
        is_new = bool(first_seen_dt and (started_at - first_seen_dt).total_seconds() < 900)
        baseline = round(float(baseline_mean), 2) if baseline_mean is not None else 0.0

        results.append({
            "template_id": t_id,
            "template": t_text or f"template_{t_id}",
            "baseline_per_window": baseline,
            "observed_count": observed_count,
            "is_new": is_new,
        })
    return results


def get_system_metrics(incident_id: int, source: Optional[str] = None) -> Dict[str, Any]:
    """Retrieve CPU, memory %, RSS (MB), and thread statistics comparing pre-incident vs during incident."""
    started_at, ended_at = _get_incident_times(incident_id)

    def _stats_for_window(start_ts, end_ts, src=None):
        q = """
            SELECT source,
                   round(avg(cpu_pct)::numeric, 2) AS cpu_avg,
                   round(max(cpu_pct)::numeric, 2) AS cpu_max,
                   round(avg(mem_pct)::numeric, 2) AS mem_pct_avg,
                   round(min(mem_rss_mb)::numeric, 2) AS rss_min,
                   round(max(mem_rss_mb)::numeric, 2) AS rss_max,
                   round(avg(mem_rss_mb)::numeric, 2) AS rss_avg,
                   round(avg(threads)::numeric, 0) AS threads_avg,
                   count(*) AS samples
            FROM metrics_samples
            WHERE ts >= %s AND ts <= %s
        """
        params = [start_ts, end_ts]
        if src:
            q += " AND source = %s"
            params.append(src)
        q += " GROUP BY source;"
        rows = fetch_all(q, tuple(params))
        res = {}
        for r in rows:
            res[r[0]] = {
                "cpu_avg": float(r[1] or 0),
                "cpu_max": float(r[2] or 0),
                "mem_pct_avg": float(r[3] or 0),
                "rss_min": float(r[4] or 0),
                "rss_max": float(r[5] or 0),
                "rss_avg": float(r[6] or 0),
                "threads_avg": int(r[7] or 0),
                "samples": r[8],
            }
        return res

    pre_start = started_at.replace(microsecond=0) - (ended_at - started_at if (ended_at - started_at).total_seconds() >= 60 else datetime.resolution * 0)
    from datetime import timedelta
    pre_start = started_at - timedelta(minutes=10)

    pre_metrics = _stats_for_window(pre_start, started_at, source)
    during_metrics = _stats_for_window(started_at, ended_at, source)

    return {
        "pre_incident": pre_metrics,
        "during_incident": during_metrics,
    }


def get_tcp_stats(incident_id: int) -> Dict[str, Any]:
    """Retrieve TCP socket state counts (ESTABLISHED, TIME_WAIT, etc.) before vs during incident."""
    started_at, ended_at = _get_incident_times(incident_id)
    from datetime import timedelta
    pre_start = started_at - timedelta(minutes=10)

    def _agg_tcp(start_ts, end_ts):
        rows = fetch_all(
            "SELECT tcp FROM metrics_samples WHERE ts >= %s AND ts <= %s AND tcp IS NOT NULL;",
            (start_ts, end_ts),
        )
        totals: Dict[str, int] = {}
        counts: Dict[str, int] = {}
        for r in rows:
            data = r[0] if isinstance(r[0], dict) else json.loads(r[0])
            for st, val in data.items():
                totals[st] = totals.get(st, 0) + int(val)
                counts[st] = counts.get(st, 0) + 1
        return {st: round(totals[st] / max(1, counts[st]), 1) for st in totals}

    return {
        "before": _agg_tcp(pre_start, started_at),
        "during": _agg_tcp(started_at, ended_at),
    }


def get_db_stats(incident_id: int) -> Dict[str, Any]:
    """Retrieve PostgreSQL activity counts, longest query, and pool stats before vs during."""
    started_at, ended_at = _get_incident_times(incident_id)
    from datetime import timedelta
    pre_start = started_at - timedelta(minutes=10)

    def _agg_db(start_ts, end_ts):
        row = fetch_one(
            """
            SELECT
                round(avg(active)::numeric, 1) AS active_avg,
                round(avg(idle)::numeric, 1) AS idle_avg,
                round(avg(idle_in_tx)::numeric, 1) AS idle_in_tx_avg,
                round(avg(waiting_locks)::numeric, 1) AS waiting_locks_avg,
                round(max(longest_query_s)::numeric, 2) AS longest_query_max
            FROM db_samples
            WHERE ts >= %s AND ts <= %s;
            """,
            (start_ts, end_ts),
        )
        sample_queries_rows = fetch_all(
            """
            SELECT sample_queries
            FROM db_samples
            WHERE ts >= %s AND ts <= %s AND sample_queries IS NOT NULL AND jsonb_array_length(sample_queries) > 0
            ORDER BY ts DESC LIMIT 3;
            """,
            (start_ts, end_ts),
        )
        sample_queries = []
        for sqr in sample_queries_rows:
            q_list = sqr[0] if isinstance(sqr[0], list) else json.loads(sqr[0])
            sample_queries.extend(q_list)

        # Pool stats from metrics_samples (filter by demo_app where the fault pool exists)
        pool_row = fetch_one(
            """
            SELECT pool
            FROM metrics_samples
            WHERE source = 'demo_app' AND ts >= %s AND ts <= %s AND pool IS NOT NULL
            ORDER BY ts DESC LIMIT 1;
            """,
            (start_ts, end_ts),
        )
        pool_data = pool_row[0] if (pool_row and pool_row[0]) else {}
        if isinstance(pool_data, str):
            try:
                pool_data = json.loads(pool_data)
            except Exception:
                pool_data = {}

        return {
            "active_avg": float(row[0] or 0) if row else 0.0,
            "idle_avg": float(row[1] or 0) if row else 0.0,
            "idle_in_tx_avg": float(row[2] or 0) if row else 0.0,
            "waiting_locks_avg": float(row[3] or 0) if row else 0.0,
            "longest_query_max": float(row[4] or 0) if row else 0.0,
            "sample_queries": sample_queries[:5],
            "pool": pool_data,
        }

    return {
        "before": _agg_db(pre_start, started_at),
        "during": _agg_db(started_at, ended_at),
    }


def get_recent_changes(incident_id: int, minutes_before: int = 60) -> List[Dict[str, Any]]:
    """Retrieve system configuration and deployment changes around the incident."""
    started_at, ended_at = _get_incident_times(incident_id)
    from datetime import timedelta
    since = started_at - timedelta(minutes=max(1, min(int(minutes_before), 120)))

    rows = fetch_all(
        "SELECT id, ts, text FROM changes WHERE ts >= %s AND ts <= %s ORDER BY ts ASC;",
        (since, ended_at),
    )
    return [
        {
            "id": r[0],
            "ts": r[1].isoformat() if r[1] else None,
            "text": r[2],
        }
        for r in rows
    ]


def get_endpoint_health(incident_id: int) -> Dict[str, Any]:
    """Retrieve per-path request counts, error rates, and p50/p95 latencies before vs during incident."""
    started_at, ended_at = _get_incident_times(incident_id)
    from datetime import timedelta
    pre_start = started_at - timedelta(minutes=10)

    def _agg_endpoints(start_ts, end_ts):
        query = """
            SELECT method, path,
                   count(*) AS requests,
                   count(*) FILTER (WHERE status >= 500 OR level = 'ERROR') AS errors,
                   PERCENTILE_CONT(0.50) WITHIN GROUP (ORDER BY latency_ms) AS p50_ms,
                   PERCENTILE_CONT(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_ms
            FROM logs
            WHERE ts >= %s AND ts <= %s AND path IS NOT NULL
            GROUP BY method, path
            ORDER BY requests DESC;
        """
        rows = fetch_all(query, (start_ts, end_ts))
        res = {}
        for r in rows:
            method, path, reqs, errs, p50, p95 = r
            endpoint_key = f"{method} {path}"
            error_rate = round(errs / max(1, reqs), 4)
            res[endpoint_key] = {
                "requests": reqs,
                "errors": errs,
                "error_rate": error_rate,
                "p50_ms": round(float(p50 or 0), 1),
                "p95_ms": round(float(p95 or 0), 1),
            }
        return res

    return {
        "before": _agg_endpoints(pre_start, started_at),
        "during": _agg_endpoints(started_at, ended_at),
    }


def submit_root_cause(**kwargs: Any) -> Dict[str, Any]:
    """Validate and finalize the structured root cause analysis result."""
    result = RootCauseResult(**kwargs)
    result.apply_confidence_rules()
    return result.model_dump()


TOOL_REGISTRY: Dict[str, Callable[..., Any]] = {
    "get_incident_overview": get_incident_overview,
    "get_log_samples": get_log_samples,
    "get_template_trends": get_template_trends,
    "get_system_metrics": get_system_metrics,
    "get_tcp_stats": get_tcp_stats,
    "get_db_stats": get_db_stats,
    "get_recent_changes": get_recent_changes,
    "get_endpoint_health": get_endpoint_health,
    "submit_root_cause": submit_root_cause,
}


ANTHROPIC_TOOLS: List[Dict[str, Any]] = [
    {
        "name": "get_incident_overview",
        "description": "Get summary metrics, active signals, start/end timestamps, and severity for an incident.",
        "input_schema": {
            "type": "object",
            "properties": {
                "incident_id": {"type": "integer", "description": "The ID of the incident to inspect."}
            },
            "required": ["incident_id"],
        },
    },
    {
        "name": "get_log_samples",
        "description": "Fetch raw log messages recorded during the incident, optionally filtered by level or template_id.",
        "input_schema": {
            "type": "object",
            "properties": {
                "incident_id": {"type": "integer", "description": "Incident ID."},
                "level": {"type": "string", "description": "Optional log level filter (ERROR, WARNING, INFO)."},
                "template_id": {"type": "integer", "description": "Optional Drain3 template ID filter."},
                "limit": {"type": "integer", "description": "Maximum number of logs to return (1-20).", "default": 20},
            },
            "required": ["incident_id"],
        },
    },
    {
        "name": "get_template_trends",
        "description": "Get Drain3 log template counts during the incident compared against normal baseline rates.",
        "input_schema": {
            "type": "object",
            "properties": {
                "incident_id": {"type": "integer", "description": "Incident ID."},
                "top_n": {"type": "integer", "description": "Top N templates by volume (max 10).", "default": 10},
            },
            "required": ["incident_id"],
        },
    },
    {
        "name": "get_system_metrics",
        "description": "Get host and demo app CPU percent, memory percent, RSS memory MB, and thread counts before vs during the incident.",
        "input_schema": {
            "type": "object",
            "properties": {
                "incident_id": {"type": "integer", "description": "Incident ID."},
                "source": {"type": "string", "description": "Optional source filter ('demo_app' or 'copilot_host')."},
            },
            "required": ["incident_id"],
        },
    },
    {
        "name": "get_tcp_stats",
        "description": "Get TCP socket connection state counts (ESTABLISHED, TIME_WAIT, CLOSE_WAIT) before vs during the incident.",
        "input_schema": {
            "type": "object",
            "properties": {
                "incident_id": {"type": "integer", "description": "Incident ID."}
            },
            "required": ["incident_id"],
        },
    },
    {
        "name": "get_db_stats",
        "description": "Get PostgreSQL active connection counts, lock waits, longest query duration, sample queries, and connection pool utilization.",
        "input_schema": {
            "type": "object",
            "properties": {
                "incident_id": {"type": "integer", "description": "Incident ID."}
            },
            "required": ["incident_id"],
        },
    },
    {
        "name": "get_recent_changes",
        "description": "Get deployments, maintenance actions, or configuration change events recorded around the incident time.",
        "input_schema": {
            "type": "object",
            "properties": {
                "incident_id": {"type": "integer", "description": "Incident ID."},
                "minutes_before": {"type": "integer", "description": "Minutes before incident start to look back.", "default": 60},
            },
            "required": ["incident_id"],
        },
    },
    {
        "name": "get_endpoint_health",
        "description": "Get per-endpoint request volume, error rate, p50 latency, and p95 latency comparing before vs during the incident.",
        "input_schema": {
            "type": "object",
            "properties": {
                "incident_id": {"type": "integer", "description": "Incident ID."}
            },
            "required": ["incident_id"],
        },
    },
    {
        "name": "submit_root_cause",
        "description": "Submit the finalized Root Cause Analysis result and conclude investigation.",
        "input_schema": {
            "type": "object",
            "properties": {
                "root_cause": {"type": "string", "description": "One sentence summary."},
                "category": {
                    "type": "string",
                    "enum": [
                        "cpu_saturation",
                        "memory_leak",
                        "db_connection_pool_exhaustion",
                        "slow_database",
                        "bad_deployment",
                        "network_tcp_leak",
                        "dependency_failure",
                        "unknown",
                    ],
                },
                "confidence": {"type": "number", "description": "Confidence score 0.0 to 1.0."},
                "summary": {"type": "string", "description": "2-3 sentence explanation."},
                "evidence": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "source": {"type": "string", "enum": ["logs", "metrics", "tcp", "db", "changes", "endpoints"]},
                            "observation": {"type": "string"},
                            "supports": {"type": "string"},
                        },
                        "required": ["source", "observation", "supports"],
                    },
                },
                "timeline": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "ts": {"type": "string"},
                            "event": {"type": "string"},
                        },
                        "required": ["ts", "event"],
                    },
                },
                "blast_radius": {"type": "string"},
                "ruled_out": {"type": "array", "items": {"type": "string"}},
                "remediation": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "priority": {"type": "integer"},
                            "action": {"type": "string"},
                            "command": {"type": "string"},
                        },
                        "required": ["priority", "action"],
                    },
                },
                "missing_information": {"type": "array", "items": {"type": "string"}},
            },
            "required": [
                "root_cause",
                "category",
                "confidence",
                "summary",
                "evidence",
                "timeline",
                "blast_radius",
                "ruled_out",
                "remediation",
                "missing_information",
            ],
        },
    },
]


def execute_tool(name: str, args: Dict[str, Any], default_incident_id: Optional[int] = None) -> str:
    """Execute a registered tool by name with arguments and return truncated string output."""
    func = TOOL_REGISTRY.get(name)
    if not func:
        return _truncate_output({"error": f"Tool '{name}' not found"})

    # Ensure incident_id is passed if tool requires it
    tool_args = dict(args or {})
    if "incident_id" not in tool_args and default_incident_id is not None and name != "submit_root_cause":
        tool_args["incident_id"] = default_incident_id

    try:
        res = func(**tool_args)
        return _truncate_output(res)
    except Exception as e:
        logger.error("Error executing tool %s: %s", name, e)
        return _truncate_output({"error": str(e)})
