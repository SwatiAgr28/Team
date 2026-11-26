# Phase 5: Incident state machine, severity calculator, and summary builder
from collections import deque
from datetime import datetime, timedelta, timezone
import json
import logging
import statistics
import threading
from typing import Any, Dict, List, Optional, Tuple

from app.config import (
    MERGE_GAP_SECONDS,
    OPEN_MIN_ANOMALOUS,
    QUIET_WINDOWS,
    settings,
)
from app.db import execute, fetch_all, fetch_one, increment_counter
from app.events import publish
from app.pipeline.windower import Window

logger = logging.getLogger("copilot.incidents")

SEVERITY_ORDER = {
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


def calculate_severity_points(
    peak_score: float,
    anomalous_windows: int,
    error_count: int,
    max_http_5xx_rate: float,
) -> int:
    """Calculate severity points strictly per Section 8.5 formula.
    points = peak_score>=0.8 -> 2 else 1
           + anomalous_windows>=3 -> 1
           + >=9 -> 1 more
           + error_count>=20 -> 1
           + http_5xx_rate max>=0.3 -> 1
    """
    points = 2 if peak_score >= 0.8 else 1
    if anomalous_windows >= 3:
        points += 1
    if anomalous_windows >= 9:
        points += 1
    if error_count >= 20:
        points += 1
    if max_http_5xx_rate >= 0.3:
        points += 1
    return points


def points_to_severity(points: int) -> str:
    """Map points to severity: <=1 low, 2 medium, 3 high, >=4 critical."""
    if points <= 1:
        return "low"
    elif points == 2:
        return "medium"
    elif points == 3:
        return "high"
    else:
        return "critical"


def max_severity(sev1: str, sev2: str) -> str:
    """Enforce monotonicity: severity never decreases while open."""
    rank1 = SEVERITY_ORDER.get(sev1, 1)
    rank2 = SEVERITY_ORDER.get(sev2, 1)
    return sev1 if rank1 >= rank2 else sev2


class IncidentManager:
    """State machine evaluated once per window to manage incident lifecycle."""

    def __init__(
        self,
        open_min_anomalous: int = OPEN_MIN_ANOMALOUS,
        merge_gap_seconds: int = MERGE_GAP_SECONDS,
        quiet_windows: int = QUIET_WINDOWS,
    ):
        self._open_min_anomalous = open_min_anomalous
        self._merge_gap_seconds = merge_gap_seconds
        self._quiet_windows = quiet_windows
        self._lock = threading.Lock()

        # State tracking
        self.active_incident_id: Optional[int] = None
        self.last_closed_incident_id: Optional[int] = None
        self.last_closed_at: Optional[datetime] = None
        self.last_anomaly_ts: Optional[datetime] = None
        self.consecutive_quiet_windows: int = 0
        self.pending_anomalous: List[Tuple[Window, Dict[str, Any]]] = []

        # Current active incident state
        self.current_started_at: Optional[datetime] = None
        self.current_severity: str = "low"
        self.current_peak_score: float = 0.0
        self.current_anomalous_windows: int = 0
        self.current_error_count: int = 0
        self.current_max_http_5xx_rate: float = 0.0
        self.current_error_samples: List[str] = []
        self.current_status_counts: Dict[str, int] = {}
        self.current_endpoint_stats: Dict[str, Dict[str, Any]] = {}
        self.current_template_counts: Dict[int, int] = {}
        self.current_new_templates: int = 0
        self.current_volume_sum: int = 0
        self.current_peak_p95: float = 0.0

    @property
    def open_min_anomalous(self) -> int:
        return getattr(settings, "open_min_anomalous", self._open_min_anomalous)

    @property
    def merge_gap_seconds(self) -> int:
        return getattr(settings, "merge_gap_seconds", self._merge_gap_seconds)

    @property
    def quiet_windows(self) -> int:
        return getattr(settings, "quiet_windows", self._quiet_windows)

    def reset(self):
        """Reset state machine for detector resets and testing."""
        with self._lock:
            self.active_incident_id = None
            self.last_closed_incident_id = None
            self.last_closed_at = None
            self.last_anomaly_ts = None
            self.consecutive_quiet_windows = 0
            self.pending_anomalous.clear()

            self.current_started_at = None
            self.current_severity = "low"
            self.current_peak_score = 0.0
            self.current_anomalous_windows = 0
            self.current_error_count = 0
            self.current_max_http_5xx_rate = 0.0
            self.current_error_samples.clear()
            self.current_status_counts.clear()
            self.current_endpoint_stats.clear()
            self.current_template_counts.clear()
            self.current_new_templates = 0
            self.current_volume_sum = 0
            self.current_peak_p95 = 0.0

    def process_window(self, window: Window, score_result: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Evaluate state machine for a single scored window."""
        with self._lock:
            # During warm-up, never open or update incidents
            if score_result.get("warmup", False):
                return None

            is_anomaly = bool(score_result.get("is_anomaly", False))
            now_ts = window.window_start

            if is_anomaly:
                return self._handle_anomalous_window(window, score_result, now_ts)
            else:
                return self._handle_quiet_window(window, score_result, now_ts)

    def _handle_anomalous_window(
        self, window: Window, score_result: Dict[str, Any], now_ts: datetime
    ) -> Optional[Dict[str, Any]]:
        """Handle an anomalous window according to merge gap and opening rules."""
        # Case 1: Active incident open -> update and attach
        if self.active_incident_id is not None:
            gap = (now_ts - self.last_anomaly_ts).total_seconds() if self.last_anomaly_ts else 0
            if gap <= self.merge_gap_seconds:
                self.consecutive_quiet_windows = 0
                self.last_anomaly_ts = now_ts
                return self._update_active_incident(window, score_result)

        # Case 2: Recently closed incident within merge gap -> reopen
        if self.active_incident_id is None and self.last_closed_incident_id is not None:
            ref_ts = self.last_closed_at or self.last_anomaly_ts
            gap = (now_ts - ref_ts).total_seconds() if ref_ts else 999999
            if gap <= self.merge_gap_seconds:
                incident_id = self.last_closed_incident_id
                self.active_incident_id = incident_id
                self.last_closed_incident_id = None
                self.last_closed_at = None
                self.consecutive_quiet_windows = 0
                self.last_anomaly_ts = now_ts
                return self._reopen_incident(incident_id, window, score_result)

        # Case 3: No active incident -> buffer pending anomalous windows within merge gap
        # Purge pending older than merge_gap_seconds
        self.pending_anomalous = [
            (w, s)
            for w, s in self.pending_anomalous
            if (now_ts - w.window_start).total_seconds() <= self.merge_gap_seconds
        ]
        self.pending_anomalous.append((window, score_result))

        # Check if threshold reached to open
        if len(self.pending_anomalous) >= self.open_min_anomalous:
            opened = self._open_new_incident(self.pending_anomalous)
            self.pending_anomalous.clear()
            self.consecutive_quiet_windows = 0
            self.last_anomaly_ts = now_ts
            return opened

        return None

    def _handle_quiet_window(
        self, window: Window, score_result: Dict[str, Any], now_ts: datetime
    ) -> Optional[Dict[str, Any]]:
        """Handle a quiet non-anomalous window."""
        # Purge expired pending anomalous windows
        if self.pending_anomalous:
            self.pending_anomalous = [
                (w, s)
                for w, s in self.pending_anomalous
                if (now_ts - w.window_start).total_seconds() <= self.merge_gap_seconds
            ]

        if self.active_incident_id is not None:
            self.consecutive_quiet_windows += 1
            if self.consecutive_quiet_windows >= self.quiet_windows:
                # Close incident
                closed = self._close_active_incident(window.window_end)
                self.last_closed_incident_id = self.active_incident_id
                self.last_closed_at = now_ts
                self.active_incident_id = None
                self.consecutive_quiet_windows = 0
                return closed

        return None

    def _open_new_incident(self, windows: List[Tuple[Window, Dict[str, Any]]]) -> Dict[str, Any]:
        """Create and open a new incident from buffered anomalous windows."""
        first_w, _ = windows[0]
        latest_w, _ = windows[-1]
        self.current_started_at = first_w.window_start

        # Initialize accumulators
        self.current_peak_score = max(s["score"] for _, s in windows)
        self.current_anomalous_windows = len(windows)
        self.current_error_count = sum(w.error_count for w, _ in windows)
        self.current_max_http_5xx_rate = max(w.features.get("http_5xx_rate", 0.0) for w, _ in windows)
        self.current_error_samples = []
        self.current_status_counts = {}
        self.current_endpoint_stats = {}
        self.current_template_counts = {}
        self.current_new_templates = sum(w.new_templates for w, _ in windows)
        self.current_volume_sum = sum(w.log_count for w, _ in windows)
        self.current_peak_p95 = max(w.p95_ms for w, _ in windows)

        for w, _ in windows:
            self._accumulate_window_metrics(w)

        points = calculate_severity_points(
            self.current_peak_score,
            self.current_anomalous_windows,
            self.current_error_count,
            self.current_max_http_5xx_rate,
        )
        self.current_severity = points_to_severity(points)
        title = self._generate_title()
        summary = self._build_summary(self.current_started_at, latest_w.window_end)

        incident_id = self._db_insert_incident(
            started_at=self.current_started_at,
            severity=self.current_severity,
            peak_score=self.current_peak_score,
            anomalous_windows=self.current_anomalous_windows,
            error_count=self.current_error_count,
            title=title,
            summary=summary,
        )
        self.active_incident_id = incident_id

        # Attach windows
        for w, s in windows:
            self._db_attach_window(incident_id, w.window_start, s["score"])

        try:
            increment_counter("incidents_opened", 1)
        except Exception as e:
            logger.debug("Error incrementing incidents_opened: %s", e)

        record = {
            "id": incident_id,
            "started_at": self.current_started_at.isoformat(),
            "ended_at": None,
            "status": "open",
            "severity": self.current_severity,
            "peak_score": round(self.current_peak_score, 4),
            "anomalous_windows": self.current_anomalous_windows,
            "error_count": self.current_error_count,
            "title": title,
            "summary": summary,
            "rca_status": "none",
        }
        publish("incident_opened", record)
        logger.info("Incident #%d OPENED: %s (severity=%s)", incident_id, title, self.current_severity)
        self._check_rca_trigger(incident_id)
        return record

    def _update_active_incident(self, window: Window, score_result: Dict[str, Any]) -> Dict[str, Any]:
        """Attach an anomalous window to active open incident and update stats."""
        incident_id = self.active_incident_id
        score = score_result.get("score", 0.0)

        # Attach window
        self._db_attach_window(incident_id, window.window_start, score)

        # Update accumulators
        self.current_anomalous_windows += 1
        self.current_peak_score = max(self.current_peak_score, score)
        self.current_error_count += window.error_count
        self.current_max_http_5xx_rate = max(
            self.current_max_http_5xx_rate, window.features.get("http_5xx_rate", 0.0)
        )
        self.current_new_templates += window.new_templates
        self.current_volume_sum += window.log_count
        self.current_peak_p95 = max(self.current_peak_p95, window.p95_ms)
        self._accumulate_window_metrics(window)

        # Monotonic severity update
        points = calculate_severity_points(
            self.current_peak_score,
            self.current_anomalous_windows,
            self.current_error_count,
            self.current_max_http_5xx_rate,
        )
        calculated_severity = points_to_severity(points)
        self.current_severity = max_severity(self.current_severity, calculated_severity)

        title = self._generate_title()
        summary = self._build_summary(self.current_started_at or window.window_start, window.window_end)

        self._db_update_incident(
            incident_id=incident_id,
            status="open",
            ended_at=None,
            severity=self.current_severity,
            peak_score=self.current_peak_score,
            anomalous_windows=self.current_anomalous_windows,
            error_count=self.current_error_count,
            title=title,
            summary=summary,
        )

        record = {
            "id": incident_id,
            "started_at": self.current_started_at.isoformat() if self.current_started_at else window.window_start.isoformat(),
            "ended_at": None,
            "status": "open",
            "severity": self.current_severity,
            "peak_score": round(self.current_peak_score, 4),
            "anomalous_windows": self.current_anomalous_windows,
            "error_count": self.current_error_count,
            "title": title,
            "summary": summary,
            "rca_status": "none",
        }
        publish("incident_updated", record)
        logger.info("Incident #%d UPDATED: windows=%d severity=%s", incident_id, self.current_anomalous_windows, self.current_severity)
        self._check_rca_trigger(incident_id)
        return record

    def _reopen_incident(self, incident_id: int, window: Window, score_result: Dict[str, Any]) -> Dict[str, Any]:
        """Reopen a recently closed incident within the merge gap."""
        score = score_result.get("score", 0.0)
        self._db_attach_window(incident_id, window.window_start, score)

        self.current_anomalous_windows += 1
        self.current_peak_score = max(self.current_peak_score, score)
        self.current_error_count += window.error_count
        self.current_max_http_5xx_rate = max(
            self.current_max_http_5xx_rate, window.features.get("http_5xx_rate", 0.0)
        )
        self.current_new_templates += window.new_templates
        self.current_volume_sum += window.log_count
        self.current_peak_p95 = max(self.current_peak_p95, window.p95_ms)
        self._accumulate_window_metrics(window)

        points = calculate_severity_points(
            self.current_peak_score,
            self.current_anomalous_windows,
            self.current_error_count,
            self.current_max_http_5xx_rate,
        )
        calculated_severity = points_to_severity(points)
        self.current_severity = max_severity(self.current_severity, calculated_severity)

        title = self._generate_title()
        summary = self._build_summary(self.current_started_at or window.window_start, window.window_end)

        self._db_update_incident(
            incident_id=incident_id,
            status="open",
            ended_at=None,
            severity=self.current_severity,
            peak_score=self.current_peak_score,
            anomalous_windows=self.current_anomalous_windows,
            error_count=self.current_error_count,
            title=title,
            summary=summary,
        )

        record = {
            "id": incident_id,
            "started_at": self.current_started_at.isoformat() if self.current_started_at else window.window_start.isoformat(),
            "ended_at": None,
            "status": "open",
            "severity": self.current_severity,
            "peak_score": round(self.current_peak_score, 4),
            "anomalous_windows": self.current_anomalous_windows,
            "error_count": self.current_error_count,
            "title": title,
            "summary": summary,
            "rca_status": "none",
        }
        publish("incident_updated", record)
        logger.info("Incident #%d REOPENED within merge gap", incident_id)
        self._check_rca_trigger(incident_id)
        return record

    def _close_active_incident(self, ended_at: datetime) -> Dict[str, Any]:
        """Close active incident after QUIET_WINDOWS quiet windows."""
        incident_id = self.active_incident_id
        self._db_close_incident(incident_id, ended_at)

        record = {
            "id": incident_id,
            "started_at": self.current_started_at.isoformat() if self.current_started_at else None,
            "ended_at": ended_at.isoformat(),
            "status": "resolved",
            "severity": self.current_severity,
            "peak_score": round(self.current_peak_score, 4),
            "anomalous_windows": self.current_anomalous_windows,
            "error_count": self.current_error_count,
            "title": self._generate_title(),
            "rca_status": "none",
        }
        publish("incident_closed", record)
        logger.info("Incident #%d RESOLVED after quiet period", incident_id)
        return record

    def force_resolve_active(self, incident_id: int, ended_at: Optional[datetime] = None):
        """Force-resolve in-memory incident state when resolved via API."""
        with self._lock:
            now_ts = ended_at or datetime.now(timezone.utc)
            if self.active_incident_id == incident_id:
                self.last_closed_incident_id = self.active_incident_id
                self.last_closed_at = now_ts - timedelta(seconds=self._merge_gap_seconds + 5)
                self.active_incident_id = None
                self.consecutive_quiet_windows = 0
                self.pending_anomalous.clear()
                logger.info("Incident #%d forcibly resolved in memory via API", incident_id)

    def _accumulate_window_metrics(self, window: Window):
        """Aggregate per-window statistics into incident state."""
        # Error samples: keep up to 10 distinct messages
        for msg in window.error_samples:
            if msg not in self.current_error_samples:
                self.current_error_samples.append(msg)
        if len(self.current_error_samples) > 10:
            self.current_error_samples = self.current_error_samples[-10:]

        # Status breakdown
        for status_code, cnt in window.status_counts.items():
            k = str(status_code)
            self.current_status_counts[k] = self.current_status_counts.get(k, 0) + cnt

        # Template counts
        for t_id, cnt in window.template_counts.items():
            self.current_template_counts[t_id] = self.current_template_counts.get(t_id, 0) + cnt

        # Endpoint stats
        for ep_key, stats in window.endpoint_stats.items():
            if ep_key not in self.current_endpoint_stats:
                self.current_endpoint_stats[ep_key] = {"count": 0, "errors": 0, "latencies": []}
            cur = self.current_endpoint_stats[ep_key]
            cur["count"] += stats.get("count", 0)
            cur["errors"] += stats.get("errors", 0)
            cur["latencies"].extend(stats.get("latencies", []))

    def _generate_title(self) -> str:
        """Auto-generate incident title from the dominant signal per Section 8.5."""
        # 1. Total volume outage drop
        if self.current_volume_sum == 0:
            return "Log volume drop"

        # 2. Evaluate signals across all tracked endpoints
        candidates: List[Tuple[str, str, float, float]] = []
        if self.current_endpoint_stats:
            for ep, s in self.current_endpoint_stats.items():
                c = s.get("count", 0)
                errs = s.get("errors", 0)
                error_rate = (errs / c) if c > 0 else 0.0
                lats = s.get("latencies", [])

                p95 = 0.0
                if lats:
                    sorted_lats = sorted(lats)
                    k = (len(sorted_lats) - 1) * 0.95
                    f = int(k)
                    cl = min(f + 1, len(sorted_lats) - 1)
                    p95 = float(sorted_lats[f] + (k - f) * (sorted_lats[cl] - sorted_lats[f]))

                # Baseline p95 in healthy system is < 50ms (typically 2-10ms).
                # A jump beyond 200ms is elevated; >= 1500ms reaches full scale 1.0.
                latency_severity = min(max(0.0, (p95 - 50.0) / 1500.0), 1.0) if p95 >= 200.0 else 0.0
                error_severity = error_rate

                if latency_severity > error_severity and p95 >= 500.0:
                    candidates.append(("latency", ep, latency_severity, p95))
                elif errs > 0 or error_rate > 0.05:
                    candidates.append(("error", ep, error_severity, float(errs)))

        if candidates:
            # Sort by severity score descending, then raw metric descending
            candidates.sort(key=lambda x: (x[2], x[3]), reverse=True)
            top_signal, top_ep, _, _ = candidates[0]
            if top_signal == "latency":
                return f"Latency anomaly on {top_ep}"
            elif top_signal == "error":
                return f"Error spike on {top_ep}"

        # 3. Global latency anomaly check if endpoint stats did not isolate a specific endpoint
        if self.current_peak_p95 >= 500.0:
            return "Latency anomaly on shop service"

        # 4. New error pattern
        if self.current_new_templates > 0 and self.current_error_count > 0:
            return "New error pattern detected"

        # 5. Generic error spike fallback
        if self.current_error_count > 0:
            return "Error spike on shop service"

        return "System anomaly detected"

    def _build_summary(self, started_at: datetime, ended_at: datetime) -> Dict[str, Any]:
        """Construct structured summary JSON per Section 8.5."""
        # 1. Top templates with baseline comparisons
        top_templates = self._get_top_templates()

        # 2. Error samples: 3 distinct recent ERROR messages
        error_samples = self.current_error_samples[-3:] if self.current_error_samples else []

        # 3. Affected endpoints
        affected_endpoints = []
        for ep_key, stats in self.current_endpoint_stats.items():
            cnt = stats.get("count", 0)
            errs = stats.get("errors", 0)
            err_rate = round(errs / max(1, cnt), 4)
            lats = stats.get("latencies", [])
            p95 = 0.0
            if lats:
                s = sorted(lats)
                k = (len(s) - 1) * 0.95
                f = int(k)
                c = min(f + 1, len(s) - 1)
                p95 = round(float(s[f] + (k - f) * (s[c] - s[f])), 2)

            affected_endpoints.append({
                "path": ep_key,
                "error_rate": err_rate,
                "p95_ms": p95,
            })
        affected_endpoints.sort(key=lambda x: (x["error_rate"], x["p95_ms"]), reverse=True)

        # 4. Change events within -10 min of started_at up to ended_at
        change_events = self._get_recent_changes(started_at, ended_at)

        # 5. Signals
        signals = []
        if self.current_volume_sum == 0:
            signals.append("volume=0 (outage)")
        else:
            signals.append(f"peak_score={round(self.current_peak_score, 4)}")
            if self.current_error_count > 0:
                signals.append(f"errors={self.current_error_count}")
            if self.current_max_http_5xx_rate > 0:
                signals.append(f"max_5xx_rate={round(self.current_max_http_5xx_rate, 4)}")
            if self.current_peak_p95 > 50:
                signals.append(f"peak_p95_ms={round(self.current_peak_p95, 2)}")
            if self.current_new_templates > 0:
                signals.append(f"new_templates={self.current_new_templates}")

        return {
            "window_start": started_at.isoformat(),
            "window_end": ended_at.isoformat(),
            "top_templates": top_templates,
            "error_samples": error_samples,
            "affected_endpoints": affected_endpoints,
            "status_breakdown": self.current_status_counts,
            "change_events": change_events,
            "signals": signals,
        }

    def _get_top_templates(self) -> List[Dict[str, Any]]:
        """Fetch template descriptions and baselines to compute per-window ratios."""
        if not self.current_template_counts:
            return []

        w_count = max(1, self.current_anomalous_windows)
        top_items = sorted(self.current_template_counts.items(), key=lambda x: x[1], reverse=True)[:10]
        template_ids = [t_id for t_id, _ in top_items]

        # Query template details
        template_text_map: Dict[int, str] = {}
        try:
            rows = fetch_all("SELECT id, template FROM templates WHERE id = ANY(%s);", (template_ids,))
            for r in rows:
                template_text_map[r[0]] = r[1]
        except Exception as e:
            logger.debug("Failed querying templates: %s", e)

        # Query template baselines
        baseline_map: Dict[int, float] = {}
        try:
            b_rows = fetch_all("SELECT template_id, mean FROM template_baselines WHERE template_id = ANY(%s);", (template_ids,))
            for r in b_rows:
                baseline_map[r[0]] = float(r[1])
        except Exception as e:
            logger.debug("Failed querying template_baselines: %s", e)

        res = []
        for t_id, cnt in top_items:
            now_per_window = round(cnt / w_count, 2)
            base_mean = round(baseline_map.get(t_id, 0.0), 2)
            if base_mean > 0:
                ratio = round(now_per_window / base_mean, 2)
                is_new = False
            else:
                ratio = 999.0 if now_per_window > 0 else 1.0
                is_new = True

            res.append({
                "template_id": t_id,
                "template": template_text_map.get(t_id, f"Template #{t_id}"),
                "baseline_per_window": base_mean,
                "now_per_window": now_per_window,
                "ratio": ratio,
                "is_new": is_new,
            })

        res.sort(key=lambda x: x["ratio"], reverse=True)
        return res

    def _get_recent_changes(self, started_at: datetime, ended_at: datetime) -> List[Dict[str, str]]:
        """Query changes log between started_at - 10 min and ended_at."""
        t_start = started_at - timedelta(minutes=10)
        try:
            rows = fetch_all(
                "SELECT ts, text FROM changes WHERE ts >= %s AND ts <= %s ORDER BY ts ASC;",
                (t_start, ended_at),
            )
            return [{"ts": r[0].isoformat(), "text": r[1]} for r in rows]
        except Exception as e:
            logger.debug("Failed querying changes: %s", e)
            return []

    # Database abstraction methods
    def _db_insert_incident(
        self,
        started_at: datetime,
        severity: str,
        peak_score: float,
        anomalous_windows: int,
        error_count: int,
        title: str,
        summary: Dict[str, Any],
    ) -> int:
        sql = """
            INSERT INTO incidents (
                started_at, status, severity, peak_score, anomalous_windows, error_count, title, summary, rca_status
            ) VALUES (
                %s, 'open', %s, %s, %s, %s, %s, %s, 'none'
            ) RETURNING id;
        """
        try:
            row = fetch_one(
                sql,
                (
                    started_at,
                    severity,
                    peak_score,
                    anomalous_windows,
                    error_count,
                    title,
                    json.dumps(summary),
                ),
            )
            return int(row[0]) if row else 1
        except Exception as e:
            logger.error("Failed to insert incident into DB: %s", e)
            return 1

    def _db_attach_window(self, incident_id: int, ts: datetime, score: float):
        sql = """
            INSERT INTO incident_windows (incident_id, ts, score)
            VALUES (%s, %s, %s)
            ON CONFLICT (incident_id, ts) DO NOTHING;
        """
        try:
            execute(sql, (incident_id, ts, score))
        except Exception as e:
            logger.error("Failed to attach window to incident: %s", e)

    def _db_update_incident(
        self,
        incident_id: int,
        status: str,
        ended_at: Optional[datetime],
        severity: str,
        peak_score: float,
        anomalous_windows: int,
        error_count: int,
        title: str,
        summary: Dict[str, Any],
    ):
        sql = """
            UPDATE incidents SET
                status = %s,
                ended_at = %s,
                severity = %s,
                peak_score = %s,
                anomalous_windows = %s,
                error_count = %s,
                title = %s,
                summary = %s
            WHERE id = %s;
        """
        try:
            execute(
                sql,
                (
                    status,
                    ended_at,
                    severity,
                    peak_score,
                    anomalous_windows,
                    error_count,
                    title,
                    json.dumps(summary),
                    incident_id,
                ),
            )
        except Exception as e:
            logger.error("Failed to update incident in DB: %s", e)

    def _check_rca_trigger(self, incident_id: int):
        """Check RCA trigger policy and spawn background RCA run if conditions met."""
        try:
            from app.agent.rca import rca_policy_manager
            row = fetch_one("SELECT rca_status FROM incidents WHERE id = %s;", (incident_id,))
            rca_status = row[0] if row else "none"

            can, reason = rca_policy_manager.can_trigger(
                incident_id=incident_id,
                severity=self.current_severity,
                anomalous_windows=self.current_anomalous_windows,
                rca_status=rca_status,
            )
            if can:
                logger.info("Triggering automatic RCA for incident #%d (severity=%s, windows=%d)", incident_id, self.current_severity, self.current_anomalous_windows)
                th = threading.Thread(
                    target=rca_policy_manager.trigger_rca,
                    args=(incident_id, self.current_severity),
                    daemon=True,
                    name=f"rca-worker-{incident_id}",
                )
                th.start()
            else:
                logger.debug("RCA trigger not met for incident #%d: %s", incident_id, reason)
        except Exception as e:
            logger.debug("Error checking RCA trigger: %s", e)

    def _db_close_incident(self, incident_id: int, ended_at: datetime):
        sql = "UPDATE incidents SET status = 'resolved', ended_at = %s WHERE id = %s;"
        try:
            execute(sql, (ended_at, incident_id))
            from app.agent.rca import rca_policy_manager
            rca_policy_manager.mark_incident_skipped(incident_id)
        except Exception as e:
            logger.error("Failed to close incident in DB: %s", e)
