# Phase 6: TCP socket state counts from /proc/net/tcp and ss fallback
import logging
import os
import subprocess
from typing import Dict, Optional

logger = logging.getLogger("copilot.monitoring.tcp")

TCP_STATES: Dict[str, str] = {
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

SS_STATE_MAP: Dict[str, str] = {
    "ESTAB": "ESTABLISHED",
    "ESTABLISHED": "ESTABLISHED",
    "SYN-SENT": "SYN_SENT",
    "SYN_SENT": "SYN_SENT",
    "SYN-RECV": "SYN_RECV",
    "SYN_RECV": "SYN_RECV",
    "FIN-WAIT-1": "FIN_WAIT1",
    "FIN_WAIT1": "FIN_WAIT1",
    "FIN-WAIT-2": "FIN_WAIT2",
    "FIN_WAIT2": "FIN_WAIT2",
    "TIME-WAIT": "TIME_WAIT",
    "TIME_WAIT": "TIME_WAIT",
    "UNCONN": "CLOSE",
    "CLOSE": "CLOSE",
    "CLOSE-WAIT": "CLOSE_WAIT",
    "CLOSE_WAIT": "CLOSE_WAIT",
    "LAST-ACK": "LAST_ACK",
    "LAST_ACK": "LAST_ACK",
    "LISTEN": "LISTEN",
    "CLOSING": "CLOSING",
}


def _empty_counts() -> Dict[str, int]:
    return {name: 0 for name in TCP_STATES.values()}


def parse_proc_net_tcp_file(filepath: str, counts: Dict[str, int]) -> bool:
    """Read a /proc/net/tcp file and increment socket counts."""
    if not os.path.exists(filepath):
        return False
    try:
        with open(filepath, "r", encoding="ascii", errors="ignore") as f:
            lines = f.readlines()
        for line in lines[1:]:
            parts = line.strip().split()
            if len(parts) >= 4:
                st = parts[3].upper()
                state_name = TCP_STATES.get(st)
                if state_name:
                    counts[state_name] = counts.get(state_name, 0) + 1
        return True
    except Exception as e:
        logger.debug("Failed reading %s: %s", filepath, e)
        return False


def parse_ss_fallback() -> Optional[Dict[str, int]]:
    """Fallback parser using `ss -tan` command."""
    try:
        res = subprocess.run(
            ["ss", "-tan"],
            capture_output=True,
            text=True,
            timeout=1.0,
            check=False,
        )
        if res.returncode != 0 or not res.stdout:
            return None

        counts = _empty_counts()
        lines = res.stdout.strip().split("\n")
        for line in lines[1:]:  # skip header
            parts = line.strip().split()
            if parts:
                st_raw = parts[0].upper()
                mapped = SS_STATE_MAP.get(st_raw)
                if mapped:
                    counts[mapped] = counts.get(mapped, 0) + 1
        return counts
    except Exception as e:
        logger.debug("ss fallback failed: %s", e)
        return None


def get_tcp_stats() -> Dict[str, int]:
    """Return TCP socket state counts with 11 standard states.
    
    Tries /proc/net/tcp and /proc/net/tcp6 first; falls back to `ss -tan`
    if proc files are unavailable (e.g. non-Linux host tests).
    """
    counts = _empty_counts()
    found_any = False

    for proc_path in ("/proc/net/tcp", "/proc/net/tcp6"):
        if parse_proc_net_tcp_file(proc_path, counts):
            found_any = True

    if found_any:
        return counts

    # Fallback to ss
    ss_counts = parse_ss_fallback()
    if ss_counts is not None:
        return ss_counts

    return counts
