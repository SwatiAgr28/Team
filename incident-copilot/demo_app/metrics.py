# Phase 2: Process and system metrics handler
import os
import threading
import time
from typing import Any, Dict
import psutil

TCP_STATES = {
    "01": "ESTABLISHED",
    "02": "SYN_SENT",
    "03": "SYN_RECV",
    "04": "FIN_WAIT1",
    "05": "FIN_WAIT2",
    "06": "TIME_WAIT",
    "07": "CLOSE",
    "08": "CLOSE_WAIT",
    "09": "LAST_ACK",
    "0A": "LISTEN",
    "0B": "CLOSING",
}

# Module-level persistent process handle
_proc = psutil.Process()
_current_cpu: float = 0.0
_sampler_running = True


def _cpu_sampling_loop():
    """Continuously sample CPU percent over 1.0s windows in the background."""
    global _current_cpu
    try:
        _proc.cpu_percent(None)
    except Exception:
        pass
    while _sampler_running:
        time.sleep(1.0)
        try:
            val = _proc.cpu_percent(None)
            _current_cpu = round(val, 2)
        except Exception:
            pass


_sampler_thread = threading.Thread(target=_cpu_sampling_loop, daemon=True, name="cpu-metrics-sampler")
_sampler_thread.start()


def get_tcp_stats() -> Dict[str, int]:
    """Parse socket state counts from /proc/net/tcp and /proc/net/tcp6."""
    counts = {name: 0 for name in TCP_STATES.values()}
    for proc_file in ("/proc/net/tcp", "/proc/net/tcp6"):
        if os.path.exists(proc_file):
            try:
                with open(proc_file, "r", encoding="ascii") as f:
                    lines = f.readlines()
                for line in lines[1:]:  # skip header line
                    parts = line.strip().split()
                    if len(parts) >= 4:
                        st = parts[3].upper()
                        state_name = TCP_STATES.get(st)
                        if state_name:
                            counts[state_name] = counts.get(state_name, 0) + 1
            except Exception:
                pass
    return counts


def get_metrics_snapshot(pool: Any, faults_manager: Any, start_time: float) -> Dict[str, Any]:
    """Capture process and system metrics snapshot for /_metrics."""
    # Process CPU percent from continuous sampler
    cpu_pct = _current_cpu

    # Memory
    try:
        mem_info = _proc.memory_info()
        rss_mb = round(mem_info.rss / (1024 * 1024), 2)
    except Exception:
        rss_mb = 0.0

    try:
        system_mem_pct = psutil.virtual_memory().percent
    except Exception:
        system_mem_pct = 0.0

    try:
        threads = _proc.num_threads()
    except Exception:
        threads = 0

    try:
        load1 = round(os.getloadavg()[0], 2)
    except Exception:
        load1 = 0.0

    tcp_counts = get_tcp_stats()

    # Database connection pool stats
    pool_stats = {"size": 5, "in_use": 0, "waiting": 0}
    if pool is not None:
        try:
            stats = pool.get_stats()
            size = getattr(pool, "max_size", 5)
            available = stats.get("pool_available", 0)
            waiting = stats.get("requests_waiting", 0)
            held = len(faults_manager.held_connections) if (faults_manager and hasattr(faults_manager, "held_connections")) else 0
            in_use = max(held, size - available)
            pool_stats = {
                "size": size,
                "in_use": min(size, max(0, in_use)),
                "waiting": waiting,
            }
        except Exception:
            pass

    active_faults = faults_manager.get_active_fault_names() if faults_manager else []
    uptime_s = round(psutil.time.time() - start_time, 1)

    return {
        "cpu_pct": cpu_pct,
        "rss_mb": rss_mb,
        "mem_rss_mb": rss_mb,
        "system_mem_pct": system_mem_pct,
        "mem_pct": system_mem_pct,
        "threads": threads,
        "thread_count": threads,
        "load1": load1,
        "tcp": tcp_counts,
        "pool": pool_stats,
        "faults": active_faults,
        "uptime_s": uptime_s,
    }
