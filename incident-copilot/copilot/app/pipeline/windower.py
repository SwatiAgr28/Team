# Phase 4: 10-second fixed window aggregation and feature vector generation
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from app.config import VOLUME_CAP, WINDOW_SECONDS
from app.events import publish
from app.models import ParsedLog

logger = logging.getLogger("copilot.windower")


@dataclass
class Window:
    """Represents an aggregated 10-second time window with features and raw metrics."""

    window_start: datetime
    window_end: datetime
    log_count: int = 0
    error_count: int = 0
    warn_count: int = 0
    new_templates: int = 0
    distinct_templates: int = 0
    template_counts: Dict[int, int] = field(default_factory=dict)
    p95_ms: float = 0.0
    status_counts: Dict[int, int] = field(default_factory=dict)
    endpoint_stats: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    error_samples: List[str] = field(default_factory=list)
    http_count: int = 0
    http_5xx_count: int = 0
    features: Dict[str, float] = field(default_factory=dict)
    latencies: List[int] = field(default_factory=list)

    def compute_features(self, volume_cap: int = VOLUME_CAP) -> Dict[str, float]:
        """Compute the 40-feature vector with every value clipped to [0, 1]."""
        total = self.log_count
        feats: Dict[str, float] = {}

        # 1. Bucket hashing b0..b31: template_id % 32
        bucket_sums: Dict[int, int] = {i: 0 for i in range(32)}
        for t_id, cnt in self.template_counts.items():
            b = t_id % 32
            bucket_sums[b] += cnt

        for i in range(32):
            val = bucket_sums[i] / max(total, 1)
            feats[f"b{i}"] = max(0.0, min(1.0, round(val, 6)))

        # 2. volume: min(total_logs / VOLUME_CAP, 1)
        feats["volume"] = max(0.0, min(1.0, round(total / volume_cap, 6)))

        # 3. error_rate: ERROR + CRITICAL / total
        feats["error_rate"] = max(0.0, min(1.0, round(self.error_count / max(total, 1), 6)))

        # 4. warn_rate: WARNING / total
        feats["warn_rate"] = max(0.0, min(1.0, round(self.warn_count / max(total, 1), 6)))

        # 5. http_5xx_rate: 5xx / HTTP lines (0 if no HTTP lines)
        if self.http_count > 0:
            rate_5xx = self.http_5xx_count / self.http_count
        else:
            rate_5xx = 0.0
        feats["http_5xx_rate"] = max(0.0, min(1.0, round(rate_5xx, 6)))

        # 6. latency_p95: min(p95_latency_ms / 5000, 1) (0 if no HTTP lines)
        if self.http_count > 0 and self.latencies:
            p95 = self._calculate_p95(self.latencies)
            self.p95_ms = round(p95, 2)
            feats["latency_p95"] = max(0.0, min(1.0, round(self.p95_ms / 5000.0, 6)))
        else:
            self.p95_ms = 0.0
            feats["latency_p95"] = 0.0

        # 7. new_templates: min(new_template_count / 5, 1)
        feats["new_templates"] = max(0.0, min(1.0, round(self.new_templates / 5.0, 6)))

        # 8. distinct_templates: min(distinct / 20, 1)
        self.distinct_templates = len(self.template_counts)
        feats["distinct_templates"] = max(0.0, min(1.0, round(self.distinct_templates / 20.0, 6)))

        self.features = feats
        return feats

    @staticmethod
    def _calculate_p95(latencies: List[int]) -> float:
        """Calculate 95th percentile latency using linear interpolation."""
        if not latencies:
            return 0.0
        s = sorted(latencies)
        k = (len(s) - 1) * 0.95
        f = int(k)
        c = min(f + 1, len(s) - 1)
        d = k - f
        return float(s[f] + d * (s[c] - s[f]))


class Windower:
    """Fixed-window aggregator with wall-clock alignment and 2-second grace period."""

    def __init__(
        self,
        window_seconds: int = WINDOW_SECONDS,
        grace_seconds: float = 2.0,
        volume_cap: int = VOLUME_CAP,
        on_window_closed: Optional[Callable[[Window], None]] = None,
    ):
        self.window_seconds = window_seconds
        self.grace_seconds = grace_seconds
        self.volume_cap = volume_cap
        self.on_window_closed = on_window_closed

        self._lock = threading.Lock()
        self._active_windows: Dict[int, Window] = {}  # window_start_epoch -> Window
        self._last_emitted_epoch: Optional[int] = None
        self._running = False
        self._ticker_thread: Optional[threading.Thread] = None

    def start(self):
        """Start background ticker for closing windows and emitting empty windows."""
        if self._running:
            return
        self._running = True
        self._ticker_thread = threading.Thread(
            target=self._ticker_loop,
            daemon=True,
            name="copilot-windower-ticker",
        )
        self._ticker_thread.start()

    def stop(self):
        """Stop background ticker."""
        self._running = False
        if self._ticker_thread and self._ticker_thread.is_alive():
            self._ticker_thread.join(timeout=1.0)

    def _ticker_loop(self):
        while self._running:
            try:
                self.flush_eligible_windows()
            except Exception as e:
                logger.error("Error in windower flush: %s", e)
            time.sleep(1.0)

    def get_window_start_epoch(self, ts: datetime) -> int:
        """Align timestamp to the start of its fixed window."""
        epoch = int(ts.timestamp())
        return (epoch // self.window_seconds) * self.window_seconds

    def add_log(self, parsed: ParsedLog):
        """Assign incoming log to its corresponding 10-second window by log timestamp."""
        epoch = self.get_window_start_epoch(parsed.ts)

        with self._lock:
            # If log arrives for already emitted window, discard or log warning
            if self._last_emitted_epoch is not None and epoch <= self._last_emitted_epoch:
                logger.debug("Received late log for closed window epoch %d", epoch)
                return

            if epoch not in self._active_windows:
                start_dt = datetime.fromtimestamp(epoch, tz=timezone.utc)
                end_dt = start_dt + timedelta(seconds=self.window_seconds)
                self._active_windows[epoch] = Window(window_start=start_dt, window_end=end_dt)

            win = self._active_windows[epoch]
            win.log_count += 1

            if parsed.level in ("ERROR", "CRITICAL", "FATAL"):
                win.error_count += 1
                if parsed.message not in win.error_samples and len(win.error_samples) < 10:
                    win.error_samples.append(parsed.message)
            elif parsed.level in ("WARNING", "WARN"):
                win.warn_count += 1

            if parsed.is_new_template:
                win.new_templates += 1

            t_id = parsed.template_id
            win.template_counts[t_id] = win.template_counts.get(t_id, 0) + 1

            if parsed.method and parsed.status:
                win.http_count += 1
                win.status_counts[parsed.status] = win.status_counts.get(parsed.status, 0) + 1
                if parsed.status >= 500:
                    win.http_5xx_count += 1
                if parsed.latency_ms is not None:
                    win.latencies.append(parsed.latency_ms)

                ep_key = f"{parsed.method} {parsed.path}"
                if ep_key not in win.endpoint_stats:
                    win.endpoint_stats[ep_key] = {"count": 0, "errors": 0, "latencies": []}
                ep = win.endpoint_stats[ep_key]
                ep["count"] += 1
                if parsed.status >= 500:
                    ep["errors"] += 1
                if parsed.latency_ms is not None:
                    ep["latencies"].append(parsed.latency_ms)

    def flush_eligible_windows(self, now_utc: Optional[datetime] = None) -> List[Window]:
        """Close windows older than window_end + grace_seconds and emit empty windows."""
        now = now_utc or datetime.now(timezone.utc)
        current_epoch = int(now.timestamp())

        emitted: List[Window] = []

        with self._lock:
            # If we haven't started emitting, determine starting boundary
            if self._last_emitted_epoch is None:
                if self._active_windows:
                    self._last_emitted_epoch = min(self._active_windows.keys()) - self.window_seconds
                else:
                    return []

            # Determine latest closed window boundary: window_end + grace <= now
            # window_end = epoch + window_seconds
            # condition: (epoch + window_seconds + grace_seconds) <= current_epoch
            max_closed_epoch = int(current_epoch - self.window_seconds - self.grace_seconds)
            max_closed_epoch = (max_closed_epoch // self.window_seconds) * self.window_seconds

            next_epoch = self._last_emitted_epoch + self.window_seconds
            while next_epoch <= max_closed_epoch:
                if next_epoch in self._active_windows:
                    win = self._active_windows.pop(next_epoch)
                else:
                    # Emit empty window (volume 0) so outages are detected
                    start_dt = datetime.fromtimestamp(next_epoch, tz=timezone.utc)
                    end_dt = start_dt + timedelta(seconds=self.window_seconds)
                    win = Window(window_start=start_dt, window_end=end_dt)

                win.compute_features(self.volume_cap)
                emitted.append(win)
                self._last_emitted_epoch = next_epoch
                next_epoch += self.window_seconds

        # Dispatch events and callbacks outside lock
        for win in emitted:
            try:
                publish("log_rate", {
                    "ts": win.window_start.isoformat(),
                    "log_count": win.log_count,
                    "error_count": win.error_count,
                    "warn_count": win.warn_count,
                    "p95_ms": win.p95_ms,
                    "status_counts": win.status_counts,
                })
            except Exception as e:
                logger.error("Error publishing log_rate event: %s", e)

            if self.on_window_closed:
                try:
                    self.on_window_closed(win)
                except Exception as e:
                    logger.error("Error in on_window_closed callback: %s", e)

        return emitted
