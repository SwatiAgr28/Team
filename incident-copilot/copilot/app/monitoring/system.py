# Phase 6: psutil and Linux /proc system metrics reader for copilot_host
from datetime import datetime, timezone
import logging
import os
from typing import Any, Dict, Optional
import psutil

from app.monitoring.tcp import get_tcp_stats

logger = logging.getLogger("copilot.monitoring.system")

_proc = psutil.Process()


def get_copilot_host_metrics(pool_stats: Optional[Dict[str, int]] = None) -> Dict[str, Any]:
    """Capture host and process metrics for copilot_host."""
    now_ts = datetime.now(timezone.utc)

    # CPU percentage (non-blocking)
    try:
        cpu_pct = round(psutil.cpu_percent(interval=None), 2)
    except Exception as e:
        logger.debug("Failed reading cpu_percent: %s", e)
        cpu_pct = 0.0

    # Memory utilization
    try:
        mem_pct = round(psutil.virtual_memory().percent, 2)
    except Exception as e:
        logger.debug("Failed reading virtual_memory: %s", e)
        mem_pct = 0.0

    # Process RSS in MB
    try:
        mem_info = _proc.memory_info()
        mem_rss_mb = round(mem_info.rss / (1024 * 1024), 2)
    except Exception as e:
        logger.debug("Failed reading memory_info: %s", e)
        mem_rss_mb = 0.0

    # Process thread count
    try:
        threads = _proc.num_threads()
    except Exception as e:
        logger.debug("Failed reading num_threads: %s", e)
        threads = 0

    # 1-minute load average
    try:
        load1 = round(os.getloadavg()[0], 2)
    except Exception:
        load1 = 0.0

    # TCP socket state counts
    tcp_stats = get_tcp_stats()

    return {
        "ts": now_ts,
        "source": "copilot_host",
        "cpu_pct": cpu_pct,
        "mem_pct": mem_pct,
        "mem_rss_mb": mem_rss_mb,
        "threads": threads,
        "load1": load1,
        "tcp": tcp_stats,
        "pool": pool_stats,
        "extra": {},
    }
