# Phase 6: Periodic metrics sampler background thread
from datetime import datetime, timezone
import json
import logging
import threading
import time
from typing import Any, Dict, Optional
import httpx

from app.config import DEMO_APP_URL
from app.db import insert_db_sample, insert_metrics_sample
from app.events import publish
from app.monitoring.dbstats import collect_db_stats, get_db_pool_stats
from app.monitoring.system import get_copilot_host_metrics

logger = logging.getLogger("copilot.monitoring.sampler")


class MetricsSampler:
    """Background sampler collecting demo_app, copilot_host, and database metrics every 5 seconds."""

    def __init__(self, demo_app_url: Optional[str] = None, interval_seconds: float = 5.0):
        self.demo_app_url = (demo_app_url or DEMO_APP_URL).rstrip("/")
        self.interval_seconds = interval_seconds
        self.running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        # Cached latest samples
        self.latest_demo_sample: Optional[Dict[str, Any]] = None
        self.latest_host_sample: Optional[Dict[str, Any]] = None
        self.latest_db_sample: Optional[Dict[str, Any]] = None
        self.sampling_cycles: int = 0
        self.samples_collected: int = 0  # alias for sampling_cycles
        self.records_persisted: int = 0  # total database records inserted across tables

    def get_stats(self) -> Dict[str, Any]:
        """Return operational stats for health endpoint."""
        with self._lock:
            last_s_ts = None
            if self.latest_demo_sample:
                ts_val = self.latest_demo_sample.get("ts")
                if hasattr(ts_val, "isoformat"):
                    last_s_ts = ts_val.isoformat()
                elif ts_val:
                    last_s_ts = str(ts_val)
            return {
                "running": self.running,
                "sampling_cycles": self.sampling_cycles,
                "samples_collected": self.samples_collected,
                "records_persisted": self.records_persisted,
                "last_sample_ts": last_s_ts,
            }

    def start(self):
        """Start the background sampling thread."""
        if self.running:
            return
        self.running = True
        self._thread = threading.Thread(
            target=self._sampling_loop,
            daemon=True,
            name="metrics-sampler",
        )
        self._thread.start()
        logger.info("MetricsSampler started (interval=%.1fs, target=%s)", self.interval_seconds, self.demo_app_url)

    def stop(self):
        """Stop the background sampling thread."""
        self.running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
        logger.info("MetricsSampler stopped")

    def sample_demo_app(self) -> Dict[str, Any]:
        """Fetch metrics from demo_app /_metrics endpoint or return null sample on failure."""
        now_ts = datetime.now(timezone.utc)
        url = f"{self.demo_app_url}/_metrics"

        try:
            with httpx.Client(timeout=2.5) as client:
                resp = client.get(url)

            if resp.status_code == 200:
                data = resp.json()
                return {
                    "ts": now_ts,
                    "source": "demo_app",
                    "cpu_pct": data.get("cpu_pct"),
                    "mem_pct": data.get("mem_pct"),
                    "mem_rss_mb": data.get("mem_rss_mb") or data.get("rss_mb"),
                    "threads": data.get("threads"),
                    "load1": data.get("load1"),
                    "tcp": data.get("tcp"),
                    "pool": data.get("pool"),
                    "extra": {
                        "faults": data.get("faults", []),
                        "uptime_s": data.get("uptime_s"),
                    },
                }
            else:
                return {
                    "ts": now_ts,
                    "source": "demo_app",
                    "cpu_pct": None,
                    "mem_pct": None,
                    "mem_rss_mb": None,
                    "threads": None,
                    "load1": None,
                    "tcp": None,
                    "pool": None,
                    "extra": {"error": f"HTTP {resp.status_code}: {resp.text[:100]}"},
                }
        except Exception as e:
            logger.debug("Demo app metrics unreachable at %s: %s", url, e)
            return {
                "ts": now_ts,
                "source": "demo_app",
                "cpu_pct": None,
                "mem_pct": None,
                "mem_rss_mb": None,
                "threads": None,
                "load1": None,
                "tcp": None,
                "pool": None,
                "extra": {"error": str(e)},
            }

    def sample_once(self) -> Dict[str, Any]:
        """Execute one complete sampling cycle across demo_app, copilot_host, and DB."""
        records_written = 0

        # 1. Sample demo_app
        demo_sample = self.sample_demo_app()
        try:
            insert_metrics_sample(demo_sample)
            records_written += 1
        except Exception as e:
            logger.error("Failed to persist demo_app metrics sample: %s", e)

        # 2. Sample copilot_host
        pool_stats = get_db_pool_stats()
        host_sample = get_copilot_host_metrics(pool_stats=pool_stats)
        try:
            insert_metrics_sample(host_sample)
            records_written += 1
        except Exception as e:
            logger.error("Failed to persist copilot_host metrics sample: %s", e)

        # 3. Sample PostgreSQL statistics
        db_sample: Optional[Dict[str, Any]] = None
        try:
            db_sample = collect_db_stats()
            insert_db_sample(db_sample)
            records_written += 1
        except Exception as e:
            logger.error("Failed to collect/persist DB stats: %s", e)

        # 4. Cache latest samples
        with self._lock:
            self.latest_demo_sample = demo_sample
            self.latest_host_sample = host_sample
            self.latest_db_sample = db_sample
            self.sampling_cycles += 1
            self.samples_collected = self.sampling_cycles
            self.records_persisted += records_written

        # 5. Publish metrics event
        def _iso_ts(sample: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
            if not sample:
                return None
            s = dict(sample)
            if isinstance(s.get("ts"), datetime):
                s["ts"] = s["ts"].isoformat()
            return s

        metrics_payload = {
            "demo_app": _iso_ts(demo_sample),
            "copilot_host": _iso_ts(host_sample),
            "db": _iso_ts(db_sample),
        }
        publish("metrics", metrics_payload)

        return metrics_payload

    def _sampling_loop(self):
        """Periodic background sampling loop."""
        while self.running:
            loop_start = time.time()
            try:
                self.sample_once()
            except Exception as e:
                logger.error("Unexpected error in sampling loop: %s", e)

            # Sleep remainder of interval in responsive 0.2s slices
            elapsed = time.time() - loop_start
            sleep_needed = max(0.0, self.interval_seconds - elapsed)
            end_time = time.time() + sleep_needed
            while self.running and time.time() < end_time:
                time.sleep(0.2)
