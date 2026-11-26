# Phase 6: pg_stat_activity, locks, and connection pool statistics
from datetime import datetime, timezone
import logging
from typing import Any, Dict, List, Optional

from app.db import get_pool

logger = logging.getLogger("copilot.monitoring.dbstats")


def collect_db_stats() -> Dict[str, Any]:
    """Query PostgreSQL pg_stat_activity for connection states, waiting locks,
    longest active query seconds, and up to 5 sample queries truncated to 200 chars.
    """
    now_ts = datetime.now(timezone.utc)
    pool = get_pool()

    with pool.connection() as conn:
        with conn.cursor() as cur:
            # 1. Aggregated connection state and lock counts
            cur.execute("""
                SELECT
                    count(*) FILTER (WHERE state = 'active') AS active,
                    count(*) FILTER (WHERE state = 'idle') AS idle,
                    count(*) FILTER (WHERE state LIKE 'idle in transaction%') AS idle_in_tx,
                    count(*) FILTER (WHERE wait_event_type = 'Lock') AS waiting_locks,
                    COALESCE(MAX(EXTRACT(EPOCH FROM (now() - query_start))) FILTER (WHERE state = 'active'), 0.0) AS longest_query_s
                FROM pg_stat_activity
                WHERE datname = current_database()
                  AND pid != pg_backend_pid();
            """)
            agg = cur.fetchone()
            active = int(agg[0] or 0) if agg else 0
            idle = int(agg[1] or 0) if agg else 0
            idle_in_tx = int(agg[2] or 0) if agg else 0
            waiting_locks = int(agg[3] or 0) if agg else 0
            longest_query_s = round(float(agg[4] or 0.0), 3) if agg else 0.0

            # 2. Up to 5 sample queries, preferring active/in-transaction queries, truncated to 200 chars
            cur.execute("""
                SELECT query
                FROM pg_stat_activity
                WHERE datname = current_database()
                  AND pid != pg_backend_pid()
                  AND query IS NOT NULL
                  AND state != 'idle'
                  AND query NOT LIKE '%pg_stat_activity%'
                ORDER BY query_start ASC NULLS LAST
                LIMIT 5;
            """)
            rows = cur.fetchall()
            sample_queries: List[str] = [str(r[0])[:200] for r in rows if r and r[0]]

    return {
        "ts": now_ts,
        "active": active,
        "idle": idle,
        "idle_in_tx": idle_in_tx,
        "waiting_locks": waiting_locks,
        "longest_query_s": longest_query_s,
        "sample_queries": sample_queries,
    }


def get_db_pool_stats() -> Optional[Dict[str, int]]:
    """Get stats from psycopg connection pool if available."""
    try:
        pool = get_pool()
        if pool is not None:
            stats = pool.get_stats()
            size = getattr(pool, "max_size", 10)
            available = stats.get("pool_available", 0)
            waiting = stats.get("requests_waiting", 0)
            in_use = max(0, size - available)
            return {
                "size": size,
                "in_use": in_use,
                "waiting": waiting,
            }
    except Exception as e:
        logger.debug("Failed getting connection pool stats: %s", e)
    return None
