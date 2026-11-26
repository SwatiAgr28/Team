# Phase 3 & 6: PostgreSQL connection pool, metrics, changes, and query helpers
from datetime import datetime, timezone
import json
import logging
from typing import Any, Dict, List, Optional
from psycopg_pool import ConnectionPool
from app.config import DATABASE_URL

logger = logging.getLogger("copilot.db")

_pool: Optional[ConnectionPool] = None


def init_pool(conninfo: Optional[str] = None, min_size: int = 1, max_size: int = 10) -> ConnectionPool:
    """Initialize the global PostgreSQL connection pool."""
    global _pool
    if _pool is not None:
        return _pool

    url = conninfo or DATABASE_URL
    _pool = ConnectionPool(
        conninfo=url,
        min_size=min_size,
        max_size=max_size,
        timeout=10.0,
        open=True,
    )
    logger.info("Database connection pool initialized")
    return _pool


def get_pool() -> ConnectionPool:
    """Retrieve the global connection pool, initializing with defaults if needed."""
    global _pool
    if _pool is None:
        init_pool()
    return _pool


def close_pool():
    """Safely close all connections in the pool."""
    global _pool
    if _pool is not None:
        try:
            _pool.close()
        except Exception as e:
            logger.warning("Error closing database pool: %s", e)
        _pool = None


def execute(sql: str, params: Optional[Any] = None):
    """Execute a single write query with auto-commit."""
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
        conn.commit()


def fetch_one(sql: str, params: Optional[Any] = None) -> Optional[tuple]:
    """Execute a query and fetch a single row."""
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()


def fetch_all(sql: str, params: Optional[Any] = None) -> List[tuple]:
    """Execute a query and fetch all matching rows."""
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchall()


def batch_insert_logs(logs_batch: List[Dict[str, Any]]):
    """Batch insert structured log entries into the logs table."""
    if not logs_batch:
        return

    sql = """
        INSERT INTO logs (
            ts, level, service, message, template_id, method, path, status, latency_ms
        ) VALUES (
            %(ts)s, %(level)s, %(service)s, %(message)s, %(template_id)s, %(method)s, %(path)s, %(status)s, %(latency_ms)s
        );
    """
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, logs_batch)
        conn.commit()


def batch_upsert_templates(templates_batch: Dict[int, Dict[str, Any]]):
    """Upsert mined log templates with count increments and level_hint updates."""
    if not templates_batch:
        return

    sql = """
        INSERT INTO templates (
            template_id, template, first_seen, last_seen, count, level_hint
        ) VALUES (
            %(template_id)s, %(template)s, %(first_seen)s, %(last_seen)s, %(count)s, %(level_hint)s
        )
        ON CONFLICT (template_id) DO UPDATE SET
            last_seen = EXCLUDED.last_seen,
            count = templates.count + EXCLUDED.count,
            level_hint = CASE
                WHEN EXCLUDED.level_hint = 'CRITICAL' THEN 'CRITICAL'
                WHEN templates.level_hint = 'CRITICAL' THEN 'CRITICAL'
                WHEN EXCLUDED.level_hint = 'ERROR' THEN 'ERROR'
                WHEN templates.level_hint = 'ERROR' THEN 'ERROR'
                WHEN EXCLUDED.level_hint = 'WARNING' THEN 'WARNING'
                WHEN templates.level_hint = 'WARNING' THEN 'WARNING'
                WHEN EXCLUDED.level_hint = 'INFO' THEN 'INFO'
                WHEN templates.level_hint = 'INFO' THEN 'INFO'
                ELSE EXCLUDED.level_hint
            END;
    """
    records = list(templates_batch.values())
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.executemany(sql, records)
        conn.commit()


def increment_counter(key: str, delta: int = 1):
    """Atomically increment an app_counter value."""
    sql = """
        INSERT INTO app_counters (key, value)
        VALUES (%s, %s)
        ON CONFLICT (key) DO UPDATE
        SET value = app_counters.value + EXCLUDED.value;
    """
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (key, delta))
        conn.commit()


def get_counter(key: str) -> int:
    """Retrieve an app counter value."""
    row = fetch_one("SELECT value FROM app_counters WHERE key = %s;", (key,))
    return row[0] if row else 0


def insert_change(ts: datetime, text: str) -> bool:
    """Insert an ingested deployment or maintenance change record with deduplication.
    
    Returns True if a new row was inserted, False if it was already recorded.
    """
    check_sql = "SELECT 1 FROM changes WHERE ts = %s AND text = %s LIMIT 1;"
    row = fetch_one(check_sql, (ts, text))
    if row:
        return False
    sql = "INSERT INTO changes (ts, text) VALUES (%s, %s);"
    execute(sql, (ts, text))
    return True


def insert_metrics_sample(sample: Dict[str, Any]):
    """Insert a single periodic metrics sample into metrics_samples."""
    sql = """
        INSERT INTO metrics_samples (
            ts, source, cpu_pct, mem_pct, mem_rss_mb, threads, load1, tcp, pool, extra
        ) VALUES (
            %(ts)s, %(source)s, %(cpu_pct)s, %(mem_pct)s, %(mem_rss_mb)s,
            %(threads)s, %(load1)s, %(tcp)s, %(pool)s, %(extra)s
        );
    """
    params = {
        "ts": sample.get("ts") or datetime.now(timezone.utc),
        "source": sample["source"],
        "cpu_pct": sample.get("cpu_pct"),
        "mem_pct": sample.get("mem_pct"),
        "mem_rss_mb": sample.get("mem_rss_mb"),
        "threads": sample.get("threads"),
        "load1": sample.get("load1"),
        "tcp": json.dumps(sample.get("tcp")) if sample.get("tcp") is not None else None,
        "pool": json.dumps(sample.get("pool")) if sample.get("pool") is not None else None,
        "extra": json.dumps(sample.get("extra")) if sample.get("extra") is not None else None,
    }
    execute(sql, params)


def insert_db_sample(stats: Dict[str, Any]):
    """Insert a single PostgreSQL connection and query sample into db_samples."""
    sql = """
        INSERT INTO db_samples (
            ts, active, idle, idle_in_tx, waiting_locks, longest_query_s, sample_queries
        ) VALUES (
            %(ts)s, %(active)s, %(idle)s, %(idle_in_tx)s, %(waiting_locks)s,
            %(longest_query_s)s, %(sample_queries)s
        );
    """
    params = {
        "ts": stats.get("ts") or datetime.now(timezone.utc),
        "active": stats.get("active", 0),
        "idle": stats.get("idle", 0),
        "idle_in_tx": stats.get("idle_in_tx", 0),
        "waiting_locks": stats.get("waiting_locks", 0),
        "longest_query_s": stats.get("longest_query_s", 0.0),
        "sample_queries": json.dumps(stats.get("sample_queries") or []),
    }
    execute(sql, params)


def get_latest_metrics_sample(source: str = "demo_app") -> Optional[Dict[str, Any]]:
    """Retrieve the most recent metrics sample for a given source."""
    row = fetch_one(
        """
        SELECT ts, source, cpu_pct, mem_pct, mem_rss_mb, threads, load1, tcp, pool, extra
        FROM metrics_samples
        WHERE source = %s
        ORDER BY ts DESC
        LIMIT 1;
        """,
        (source,),
    )
    if not row:
        return None
    return {
        "ts": row[0],
        "source": row[1],
        "cpu_pct": row[2],
        "mem_pct": row[3],
        "mem_rss_mb": row[4],
        "threads": row[5],
        "load1": row[6],
        "tcp": row[7],
        "pool": row[8],
        "extra": row[9],
    }


def get_latest_db_sample() -> Optional[Dict[str, Any]]:
    """Retrieve the most recent PostgreSQL stats sample."""
    row = fetch_one(
        """
        SELECT ts, active, idle, idle_in_tx, waiting_locks, longest_query_s, sample_queries
        FROM db_samples
        ORDER BY ts DESC
        LIMIT 1;
        """
    )
    if not row:
        return None
    return {
        "ts": row[0],
        "active": row[1],
        "idle": row[2],
        "idle_in_tx": row[3],
        "waiting_locks": row[4],
        "longest_query_s": row[5],
        "sample_queries": row[6],
    }
