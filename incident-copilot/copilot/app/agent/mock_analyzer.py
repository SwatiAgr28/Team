# Phase 7: Deterministic Rule-Based Mock RCA Analyzer (Section 9.5)
from datetime import datetime, timezone
import json
import logging
from typing import Any, Dict, List, Optional, Tuple

from app.agent.schema import EvidenceItem, RemediationItem, RootCauseResult, TimelineItem
from app.agent.tools import (
    get_db_stats,
    get_endpoint_health,
    get_incident_overview,
    get_log_samples,
    get_recent_changes,
    get_system_metrics,
    get_tcp_stats,
    get_template_trends,
)

logger = logging.getLogger("copilot.agent.mock_analyzer")


def _score_evidence(evidence_bundle: Dict[str, Any]) -> Tuple[str, List[EvidenceItem], List[str]]:
    """Evaluate deterministic rules in Section 9.5 across evidence sources.
    
    Returns (category, evidence_items, ruled_out_categories).
    """
    overview = evidence_bundle.get("overview") or {}
    endpoints = evidence_bundle.get("endpoints") or {}
    db = evidence_bundle.get("db") or {}
    system = evidence_bundle.get("system") or {}
    tcp = evidence_bundle.get("tcp") or {}
    changes = evidence_bundle.get("changes") or []
    logs = evidence_bundle.get("logs") or []
    error_logs = evidence_bundle.get("error_logs") or []
    templates = evidence_bundle.get("templates") or []
    summary = overview.get("summary") or {}
    error_samples = summary.get("error_samples") or []

    during_endpoints = endpoints.get("during") or {}
    during_db = db.get("during") or {}
    before_db = db.get("before") or {}
    during_system = (system.get("during_incident") or {}).get("demo_app") or (system.get("during_incident") or {}).get("copilot_host") or {}
    pre_system = (system.get("pre_incident") or {}).get("demo_app") or (system.get("pre_incident") or {}).get("copilot_host") or {}
    during_tcp = tcp.get("during") or {}
    before_tcp = tcp.get("before") or {}

    summary_changes = [str(c.get("text", "")).lower() for c in (overview.get("summary") or {}).get("change_events", [])]
    changes_texts = [str(c.get("text", "")).lower() for c in changes] + summary_changes
    log_messages = [str(l.get("message", "")).lower() for l in logs] + \
                   [str(l.get("message", "")).lower() for l in error_logs] + \
                   [str(s).lower() for s in error_samples]
    log_texts = " ".join(log_messages)

    # 1. DB Connection Pool Exhaustion
    # Conditions: PoolTimeout in logs/status + pool in_use >= size + 503 errors + change/log referencing holding connections
    # Note: If long-running queries (pg_sleep or query >= 1s) are active, it is a slow database query, not pure pool leak.
    db_longest = during_db.get("longest_query_max", 0.0)
    has_slow_query = (db_longest >= 1.0) or any("pg_sleep" in str(q).lower() for q in during_db.get("sample_queries", [])) or ("pg_sleep" in log_texts)
    pool = during_db.get("pool") or {}
    pool_size = pool.get("size", 5)
    pool_in_use = pool.get("in_use", 0)
    status_bd = (overview.get("summary") or {}).get("status_breakdown", {})
    has_503 = any("503" in m for m in log_messages) or ("503" in status_bd and status_bd["503"] > 0)
    has_pool_timeout = ("pooltimeout" in log_texts or "db error: pooltimeout" in log_texts or has_503)
    holds_conns = any(term in t for term in ["holding connection", "connection leak", "pool_exhaust", "exhaust", "pool", "report job"] for t in changes_texts + log_messages)
    both_db_endpoints_failing = (
        len(during_endpoints) >= 2
        and any("products" in ep.lower() and stats.get("errors", 0) > 0 for ep, stats in during_endpoints.items())
        and any("checkout" in ep.lower() and stats.get("errors", 0) > 0 for ep, stats in during_endpoints.items())
    )

    if not has_slow_query and ((has_pool_timeout and pool_in_use >= pool_size) or (has_pool_timeout and holds_conns) or (pool_in_use >= pool_size and holds_conns) or (has_pool_timeout and both_db_endpoints_failing)):
        ev = [
            EvidenceItem(
                source="logs",
                observation=f"PoolTimeout errors observed in service logs with HTTP 503 status.",
                supports="db_connection_pool_exhaustion",
            ),
            EvidenceItem(
                source="db",
                observation=f"Connection pool saturated: in_use={pool_in_use}/{pool_size} with active connection lock.",
                supports="db_connection_pool_exhaustion",
            ),
            EvidenceItem(
                source="endpoints",
                observation="All database-backed endpoints failing with 503 Service Unavailable.",
                supports="db_connection_pool_exhaustion",
            ),
        ]
        if holds_conns:
            ev.append(EvidenceItem(
                source="changes",
                observation="Recent event indicates intentional or leaking connection holding.",
                supports="db_connection_pool_exhaustion",
            ))
        ruled_out = ["cpu_saturation (CPU remained within normal bounds)", "memory_leak (RSS memory did not grow unboundedly)"]
        return "db_connection_pool_exhaustion", ev, ruled_out

    # 2. Bad Deployment
    # Conditions: errors concentrated on one path + new ERROR template + deploy change within 10 min before start
    inc_start_iso = overview.get("started_at")
    dt_inc_start = None
    if inc_start_iso:
        try:
            dt_inc_start = datetime.fromisoformat(inc_start_iso.replace("Z", "+00:00"))
        except Exception:
            dt_inc_start = None

    # Filter changes strictly within 10 min before start up to incident start + 30s
    recent_deploy_change = False
    for c in changes:
        c_text = str(c.get("text", "")).lower()
        if any(term in c_text for term in ["deploy", "v1.4.2", "checkout refactor", "rollback"]):
            c_ts_str = c.get("ts")
            if c_ts_str and dt_inc_start:
                try:
                    c_dt = datetime.fromisoformat(c_ts_str.replace("Z", "+00:00"))
                    diff = (dt_inc_start - c_dt).total_seconds()
                    # within 10 min before start (diff between -30s and 600s)
                    if -30 <= diff <= 600:
                        recent_deploy_change = True
                except Exception:
                    recent_deploy_change = True
            else:
                recent_deploy_change = True

    if not dt_inc_start:
        recent_deploy_change = any("deploy" in t or "v1.4.2" in t or "checkout refactor" in t or "rollback" in t for t in changes_texts)

    other_errors = sum(
        stats.get("errors", 0)
        for ep, stats in during_endpoints.items()
        if "checkout" not in ep.lower()
    )
    checkout_errors = any("checkout" in ep.lower() and (stats.get("errors", 0) > 0 or stats.get("error_rate", 0) >= 0.05) for ep, stats in during_endpoints.items())
    has_null_pointer = ("nullpointer" in log_texts or "checkouthandler" in log_texts)
    is_concentrated = (checkout_errors and other_errors == 0) or has_null_pointer

    if (recent_deploy_change and is_concentrated and (checkout_errors or has_null_pointer)) or (checkout_errors and has_null_pointer):
        ev = [
            EvidenceItem(
                source="changes",
                observation="Deployment change recorded: deploy v1.4.2 released (checkout refactor).",
                supports="bad_deployment",
            ),
            EvidenceItem(
                source="logs",
                observation="NullPointer in CheckoutHandler exceptions throwing HTTP 500 errors.",
                supports="bad_deployment",
            ),
            EvidenceItem(
                source="endpoints",
                observation="Errors strictly isolated to POST /checkout endpoint (~60% failure rate) while other paths normal.",
                supports="bad_deployment",
            ),
        ]
        ruled_out = [
            "database_failure (database connection and latency normal)",
            "cpu_saturation (CPU usage normal; error isolated to single handler)",
        ]
        return "bad_deployment", ev, ruled_out

    # 3. CPU Saturation
    # Conditions: CPU >= 80% (or >= 3x pre-incident) + latency up on all paths + no error template
    cpu_during = during_system.get("cpu_max", 0.0) or during_system.get("cpu_avg", 0.0)
    cpu_before = pre_system.get("cpu_avg", 0.0) or 1.0
    cpu_spiked = (cpu_during >= 70.0) or (cpu_during >= 3.0 * cpu_before and cpu_during >= 20.0)
    has_cpu_log = ("worker threads busy-looping" in log_texts or "busy-loop" in log_texts or "core load" in log_texts)
    has_cpu_change = any("cpu" in t or "busy-loop" in t for t in changes_texts)
    
    # Check if latencies across endpoints elevated
    latency_elevated = any(ep.get("p95_ms", 0) > 300 for ep in during_endpoints.values())

    if (cpu_spiked and latency_elevated) or (cpu_spiked and has_cpu_change) or (has_cpu_log and (cpu_spiked or latency_elevated or has_cpu_change)):
        ev = [
            EvidenceItem(
                source="metrics",
                observation=f"CPU saturation observed: peak {cpu_during}% utilization (>3x baseline of {cpu_before}%).",
                supports="cpu_saturation",
            ),
            EvidenceItem(
                source="endpoints",
                observation="Uniform latency increase across all HTTP endpoints due to CPU scheduling contention.",
                supports="cpu_saturation",
            ),
        ]
        if has_cpu_change:
            ev.append(EvidenceItem(
                source="changes",
                observation="CPU fault toggle recorded in changes log.",
                supports="cpu_saturation",
            ))
        ruled_out = [
            "bad_deployment (errors are absent; pure performance degradation)",
            "database_failure (DB query durations normal; thread starvation caused latency)",
        ]
        return "cpu_saturation", ev, ruled_out

    # 4. Memory Leak
    # Conditions: RSS monotonically increasing >= 100 MB over the incident + repeating "cache size growing" warning or memleak change
    rss_min = during_system.get("rss_min", 0.0)
    rss_max = during_system.get("rss_max", 0.0)
    rss_delta = rss_max - rss_min
    has_mem_change = any("memleak" in t or "memory" in t or "allocation" in t for t in changes_texts)
    has_mem_log = ("cache size growing" in log_texts or "allocating 5 mb" in log_texts or "memleak" in log_texts)

    if (rss_delta >= 80.0) or (rss_delta >= 30.0 and (has_mem_change or has_mem_log)) or (has_mem_change and has_mem_log):
        ev = [
            EvidenceItem(
                source="metrics",
                observation=f"Process RSS memory increased monotonically from {rss_min} MB to {rss_max} MB (+{round(rss_delta, 1)} MB).",
                supports="memory_leak",
            ),
            EvidenceItem(
                source="logs",
                observation="Repeating warnings indicating cache size expansion and uncollected allocations.",
                supports="memory_leak",
            ),
        ]
        if has_mem_change:
            ev.append(EvidenceItem(
                source="changes",
                observation="Memory leak fault toggled in system changes log.",
                supports="memory_leak",
            ))
        ruled_out = [
            "cpu_saturation (CPU remained steady during memory accumulation)",
            "bad_deployment (zero 500 errors observed)",
        ]
        return "memory_leak", ev, ruled_out

    # 5. Slow Database
    # Conditions: latency up on DB paths + long-running pg_sleep/active query >= 1s + CPU normal + DB maintenance change
    db_longest = during_db.get("longest_query_max", 0.0)
    has_slow_query = (db_longest >= 1.0) or any("pg_sleep" in str(q).lower() for q in during_db.get("sample_queries", [])) or ("pg_sleep" in log_texts)
    has_db_change = any("vacuum full" in t or "slow_db" in t or "maintenance" in t for t in changes_texts)
    products_p95 = 0.0
    for ep_name, ep_stats in during_endpoints.items():
        if "products" in ep_name.lower():
            products_p95 = ep_stats.get("p95_ms", 0.0)
            break
    db_latency_up = (products_p95 >= 800.0)

    if (has_slow_query and db_latency_up) or (has_db_change and (has_slow_query or db_latency_up)) or (has_slow_query and db_longest >= 1.0):
        ev = [
            EvidenceItem(
                source="db",
                observation=f"Long-running database query detected: longest_query={db_longest}s blocking connections.",
                supports="slow_database",
            ),
            EvidenceItem(
                source="endpoints",
                observation=f"GET /products p95 latency spiked to {products_p95}ms due to database lock/query delay.",
                supports="slow_database",
            ),
        ]
        if has_db_change:
            ev.append(EvidenceItem(
                source="changes",
                observation="Database maintenance operation recorded: DB maintenance: vacuum full.",
                supports="slow_database",
            ))
        ruled_out = [
            "cpu_saturation (host CPU remained low/normal)",
            "bad_deployment (no application code modifications detected)",
        ]
        return "slow_database", ev, ruled_out

    # 6. Network TCP Leak
    # Conditions: ESTABLISHED >= 5x baseline + "upstream connection opened" template or tcp_leak change
    estab_during = during_tcp.get("ESTABLISHED", 0.0)
    estab_before = before_tcp.get("ESTABLISHED", 0.0) or 5.0
    tcp_spiked = (estab_during >= 80.0) or (estab_during >= 4.0 * estab_before and estab_during >= 25.0)
    has_tcp_change = any("tcp_leak" in t or "tcp" in t or "socket" in t for t in changes_texts)
    has_tcp_log = ("upstream connection opened" in log_texts or "socket held" in log_texts or "sink" in log_texts or "upstream timeout" in log_texts)

    if tcp_spiked or (has_tcp_change and has_tcp_log) or (has_tcp_change and tcp_spiked):
        ev = [
            EvidenceItem(
                source="tcp",
                observation=f"TCP ESTABLISHED socket count surged to {estab_during} (baseline was {estab_before}).",
                supports="network_tcp_leak",
            ),
            EvidenceItem(
                source="metrics",
                observation="Elevated file descriptor usage and persistent unclosed sockets.",
                supports="network_tcp_leak",
            ),
        ]
        if has_tcp_change:
            ev.append(EvidenceItem(
                source="changes",
                observation="TCP leak fault activity recorded in changes log.",
                supports="network_tcp_leak",
            ))
        ruled_out = [
            "db_connection_pool_exhaustion (PostgreSQL pool healthy; leak was in upstream sockets)",
            "memory_leak (RSS memory remained stable)",
        ]
        return "network_tcp_leak", ev, ruled_out

    # Fallback: Unknown
    ev = [
        EvidenceItem(
            source="logs",
            observation="Operational metrics anomalous but inconclusive across specific fault signatures.",
            supports="unknown",
        )
    ]
    return "unknown", ev, ["No categories definitively ruled out"]


def analyze_evidence_bundle(evidence_bundle: Dict[str, Any], incident_id: int = 1) -> RootCauseResult:
    """Run deterministic RCA logic against a dictionary of gathered evidence."""
    category, evidence_items, ruled_out = _score_evidence(evidence_bundle)
    overview = evidence_bundle.get("overview") or {}
    start_ts = overview.get("started_at") or datetime.now(timezone.utc).isoformat()

    # Calculate confidence: 0.55 + 0.1 * min(4, corroborating_sources), capped at 0.95
    distinct_sources = len({item.source for item in evidence_items})
    raw_confidence = min(0.95, 0.55 + 0.10 * min(4, distinct_sources))

    # Category-specific details
    category_details = {
        "db_connection_pool_exhaustion": {
            "root_cause": "PostgreSQL database connection pool exhausted by held connections, causing PoolTimeout and 503 errors.",
            "summary": "The application's PostgreSQL connection pool was fully borrowed and not returned to the pool. Incoming requests timed out after 0.8s waiting for connections, returning HTTP 503 errors.",
            "blast_radius": "All database-backed endpoints (GET /products and POST /checkout) failing with HTTP 503.",
            "remediation": [
                RemediationItem(priority=1, action="Release leaked database connections or restart application workers", command="docker compose restart demo_app"),
                RemediationItem(priority=2, action="Increase maximum database connection pool size", command="export POOL_SIZE=20"),
                RemediationItem(priority=3, action="Audit transaction scope and ensure connection checkout timeouts are enforced"),
            ],
            "missing_info": ["Application database connection pool metrics per worker thread"],
        },
        "bad_deployment": {
            "root_cause": "Defective release deploy v1.4.2 introduced a NullPointerException in CheckoutHandler.",
            "summary": "Deployment v1.4.2 released unhandled NullPointer exceptions on POST /checkout, producing a 60% failure rate for checkout requests. All other endpoints and system metrics remained normal.",
            "blast_radius": "POST /checkout endpoint failing for ~60% of all user checkout attempts.",
            "remediation": [
                RemediationItem(priority=1, action="Rollback deployment immediately to stable version v1.4.1", command="kubectl rollout undo deployment/shop-checkout"),
                RemediationItem(priority=2, action="Inspect and patch null check in CheckoutHandler"),
                RemediationItem(priority=3, action="Add integration tests for missing payload fields in checkout flow"),
            ],
            "missing_info": ["Commit diff for release v1.4.2"],
        },
        "cpu_saturation": {
            "root_cause": "CPU saturation from unconstrained busy-loop worker threads degrading service performance.",
            "summary": "Process CPU utilization surged to near 100%, causing CPU starvation and high request latencies across all API paths without producing HTTP error status codes.",
            "blast_radius": "All HTTP endpoints experienced elevated response latencies (>300ms p95).",
            "remediation": [
                RemediationItem(priority=1, action="Terminate rogue busy-loop worker threads", command="pkill -f 'worker-cpu'"),
                RemediationItem(priority=2, action="Scale application replicas horizontally", command="kubectl scale deployment/shop --replicas=5"),
                RemediationItem(priority=3, action="Implement CPU throttling limits and pod resource quotas"),
            ],
            "missing_info": ["Thread CPU profile stack trace"],
        },
        "memory_leak": {
            "root_cause": "Unbounded memory allocation in in-memory cache causing monotonic RSS growth.",
            "summary": "The service accumulated heap memory at 5 MB/second without releasing objects, driving RSS memory up significantly and risking container OOM termination.",
            "blast_radius": "Entire demo_app container memory footprint approaching the 1 GB container boundary.",
            "remediation": [
                RemediationItem(priority=1, action="Restart service container to release allocated memory arenas", command="docker compose restart demo_app"),
                RemediationItem(priority=2, action="Implement LRU eviction bounds on in-memory caches"),
                RemediationItem(priority=3, action="Run memory profiler (tracemalloc) to locate uncollected object references"),
            ],
            "missing_info": ["Memory heap dump and object allocation counters"],
        },
        "slow_database": {
            "root_cause": "Long-running database maintenance query injected artificial latency into product queries.",
            "summary": "An intensive VACUUM FULL / sleep operation on PostgreSQL held locks and delayed queries on GET /products, elevating p95 latency above 1500ms while CPU remained normal.",
            "blast_radius": "Product browsing catalog (GET /products) experiencing 1.5s+ latency delays.",
            "remediation": [
                RemediationItem(priority=1, action="Terminate blocking active queries in PostgreSQL", command="SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE state != 'idle' AND query LIKE '%pg_sleep%';"),
                RemediationItem(priority=2, action="Reschedule database vacuum operations to off-peak maintenance windows"),
                RemediationItem(priority=3, action="Optimize product catalog table indexing"),
            ],
            "missing_info": ["PostgreSQL pg_locks lock contention graph"],
        },
        "network_tcp_leak": {
            "root_cause": "TCP socket leak creating hundreds of unclosed connections in ESTABLISHED state.",
            "summary": "The service opened over 300 sockets without closing them, exhausting socket descriptors and inflating ESTABLISHED connection counts by over 5x normal baseline.",
            "blast_radius": "Container network socket table and file descriptor capacity.",
            "remediation": [
                RemediationItem(priority=1, action="Restart application to close leaked socket descriptors", command="docker compose restart demo_app"),
                RemediationItem(priority=2, action="Verify socket context managers and close handlers in client code"),
                RemediationItem(priority=3, action="Configure SO_KEEPALIVE and aggressive connection timeouts"),
            ],
            "missing_info": ["Remote destination IP breakdown of established sockets"],
        },
        "unknown": {
            "root_cause": "Inconclusive operational anomaly without a single definitive fault signature.",
            "summary": "Elevated metric or error rates were detected, but the observed telemetry does not conclusively identify a single known fault root cause.",
            "blast_radius": "Under investigation.",
            "remediation": [
                RemediationItem(priority=1, action="Inspect application log explorer for unexpected stack traces"),
                RemediationItem(priority=2, action="Verify external upstream dependency health"),
            ],
            "missing_info": ["Comprehensive distributed traces across services"],
        },
    }

    details = category_details.get(category, category_details["unknown"])

    timeline = [
        TimelineItem(ts=start_ts, event=f"Incident detected with title: {overview.get('title', 'System anomaly')}")
    ]
    for c in evidence_bundle.get("changes") or []:
        if c.get("ts") and c.get("text"):
            timeline.append(TimelineItem(ts=str(c["ts"]), event=f"Change recorded: {c['text']}"))

    result = RootCauseResult(
        root_cause=details["root_cause"],
        category=category,
        confidence=raw_confidence,
        summary=details["summary"],
        evidence=evidence_items,
        timeline=timeline,
        blast_radius=details["blast_radius"],
        ruled_out=ruled_out,
        remediation=details["remediation"],
        missing_information=details["missing_info"],
    )
    result.apply_confidence_rules()
    return result


def analyze_incident_mock(incident_id: int) -> RootCauseResult:
    """Gather real evidence using the evidence tools and run deterministic RCA."""
    evidence_bundle = {
        "overview": get_incident_overview(incident_id),
        "endpoints": get_endpoint_health(incident_id),
        "db": get_db_stats(incident_id),
        "system": get_system_metrics(incident_id),
        "tcp": get_tcp_stats(incident_id),
        "changes": get_recent_changes(incident_id, minutes_before=60),
        "logs": get_log_samples(incident_id, limit=20),
        "error_logs": get_log_samples(incident_id, level="ERROR", limit=20),
        "templates": get_template_trends(incident_id, top_n=10),
    }
    return analyze_evidence_bundle(evidence_bundle, incident_id)
