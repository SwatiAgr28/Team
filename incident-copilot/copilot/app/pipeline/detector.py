# Phase 4: Half-Space Trees detector, rule score, adaptive threshold, and warm-up
from collections import deque
from datetime import datetime, timezone
import json
import logging
import math
import statistics
import threading
from typing import Any, Deque, Dict, List, Optional

from river.anomaly import HalfSpaceTrees

from app.config import MIN_THRESHOLD, WARMUP_WINDOWS, settings
from app.db import execute, increment_counter
from app.events import publish
from app.pipeline.baseline import BaselineTracker
from app.pipeline.windower import Window

logger = logging.getLogger("copilot.detector")


class AnomalyDetector:
    """Half-Space Trees anomaly detector with rule scoring, adaptive threshold, and warm-up."""

    def __init__(
        self,
        warmup_windows: int = WARMUP_WINDOWS,
        min_threshold: float = MIN_THRESHOLD,
        baseline_tracker: Optional[BaselineTracker] = None,
    ):
        self._warmup_windows = warmup_windows
        self._min_threshold = min_threshold
        self.baseline_tracker = baseline_tracker or BaselineTracker()

        self._lock = threading.Lock()
        self.model = HalfSpaceTrees(n_trees=25, height=15, window_size=max(10, self.warmup_windows), seed=42)
        self.windows_scored: int = 0
        self.non_anomalous_scores: Deque[float] = deque(maxlen=120)
        self.healthy_p95_history: Deque[float] = deque(maxlen=30)
        self.prior_volume: float = 0.0

    @property
    def warmup_windows(self) -> int:
        if self._warmup_windows != WARMUP_WINDOWS:
            return self._warmup_windows
        return settings.warmup_windows if settings.warmup_windows is not None else self._warmup_windows

    @warmup_windows.setter
    def warmup_windows(self, val: int):
        self._warmup_windows = int(val)

    @property
    def min_threshold(self) -> float:
        if self._min_threshold != MIN_THRESHOLD:
            return self._min_threshold
        return settings.min_threshold if settings.min_threshold is not None else self._min_threshold

    @min_threshold.setter
    def min_threshold(self, val: float):
        self._min_threshold = float(val)

    @property
    def is_warming_up(self) -> bool:
        return self.windows_scored < self.warmup_windows

    @property
    def warmup_progress(self) -> float:
        w_max = self.warmup_windows
        if w_max <= 0:
            return 1.0
        return min(1.0, round(self.windows_scored / w_max, 2))

    @property
    def state(self) -> str:
        return "warming_up" if self.is_warming_up else "ready"

    @property
    def current_threshold(self) -> float:
        return self.calculate_adaptive_threshold()

    def reset(self):
        """Reset the detector model, warm-up state, and baseline histories."""
        with self._lock:
            self.model = HalfSpaceTrees(n_trees=25, height=15, window_size=max(10, self.warmup_windows), seed=42)
            self.windows_scored = 0
            self.non_anomalous_scores.clear()
            self.healthy_p95_history.clear()
            self.prior_volume = 0.0
            self.baseline_tracker.reset()
            logger.info("Anomaly detector reset successfully")

    def _get_baseline_p95(self) -> float:
        if self.healthy_p95_history:
            return float(statistics.median(self.healthy_p95_history))
        return 20.0  # default healthy median latency ms

    def calculate_adaptive_threshold(self) -> float:
        """Calculate threshold = max(MIN_THRESHOLD, mean + 3*std) of last 120 non-anomalous scores."""
        eff_min = self.min_threshold
        if len(self.non_anomalous_scores) < 10:
            return float(eff_min)

        scores_list = list(self.non_anomalous_scores)
        mean = statistics.mean(scores_list)
        std = statistics.stdev(scores_list) if len(scores_list) > 1 else 0.0
        adaptive = mean + (3.0 * std)
        return float(max(eff_min, min(0.95, round(adaptive, 4))))

    def calculate_rule_score(self, window: Window) -> float:
        """Calculate rule-based anomaly score for deterministic fault detection."""
        feats = window.features
        error_rate = feats.get("error_rate", 0.0)
        warn_rate = feats.get("warn_rate", 0.0)
        http_5xx_rate = feats.get("http_5xx_rate", 0.0)
        volume = feats.get("volume", 0.0)
        p95_ms = window.p95_ms

        # Complete outage check: volume 0 after prior traffic
        outage_score = 1.0 if (volume == 0.0 and self.prior_volume > 0.05) else 0.0

        # Latency jump check relative to healthy baseline
        baseline_p95 = self._get_baseline_p95()
        latency_diff = max(0.0, p95_ms - baseline_p95)
        latency_jump = max(0.0, min(1.0, latency_diff / 400.0))

        # Check per-endpoint error spikes (e.g. bad_deploy on /checkout)
        ep_error_spike = 0.0
        if window.endpoint_stats:
            for ep_data in window.endpoint_stats.values():
                ep_cnt = ep_data.get("count", 0)
                if ep_cnt >= 3:
                    ep_errs = ep_data.get("errors", 0)
                    ep_rate = ep_errs / ep_cnt
                    if ep_rate >= 0.40:
                        ep_error_spike = max(ep_error_spike, ep_rate * 1.5)

        warn_score = 0.75 if warn_rate >= 0.08 else (warn_rate * 8.0)

        rule_score = max(
            error_rate * 2.0,
            http_5xx_rate * 2.0,
            warn_score,
            ep_error_spike,
            outage_score,
            latency_jump,
        )
        return float(max(0.0, min(1.0, round(rule_score, 4))))

    def score_window(self, window: Window) -> Dict[str, Any]:
        """Score an incoming window, evaluate anomaly status, update baselines, and persist score."""
        with self._lock:
            feats = window.features or window.compute_features()
            warmup = self.is_warming_up

            # 1. HST score
            if warmup:
                # During warm-up, only learn
                self.model.learn_one(feats)
                hst_score = 0.0
            else:
                try:
                    raw_hst = self.model.score_one(feats)
                    hst_score = float(max(0.0, min(1.0, raw_hst)))
                except Exception as e:
                    logger.debug("HST scoring error: %s", e)
                    hst_score = 0.0

            # 2. Rule score
            rule_score = self.calculate_rule_score(window)

            # 3. Combined score
            combined_score = max(hst_score, rule_score)

            # 4. Adaptive threshold & Anomaly decision
            threshold = self.calculate_adaptive_threshold()
            is_anomaly = (not warmup) and (combined_score >= threshold)

            # 5. Anti-poisoning model update
            if not warmup and not is_anomaly:
                self.model.learn_one(feats)

            # 6. History updates for non-anomalous windows (anti-poisoning guard)
            # Only append truly healthy scores (<= 0.25) to avoid inflating threshold
            if warmup or (not is_anomaly and combined_score <= 0.25):
                self.non_anomalous_scores.append(combined_score)
                if window.http_count > 0 and window.p95_ms > 0:
                    self.healthy_p95_history.append(window.p95_ms)
                # Update Welford template baselines
                self.baseline_tracker.update_window(
                    template_counts=window.template_counts,
                    known_template_ids=list(window.template_counts.keys()),
                    ts=window.window_start,
                )

            self.prior_volume = feats.get("volume", 0.0)
            self.windows_scored += 1

            result = {
                "ts": window.window_start,
                "score": round(combined_score, 4),
                "hst_score": round(hst_score, 4),
                "rule_score": round(rule_score, 4),
                "threshold": round(threshold, 4),
                "is_anomaly": is_anomaly,
                "warmup": warmup,
                "log_count": window.log_count,
                "error_count": window.error_count,
                "new_templates": window.new_templates,
                "features": feats,
            }

        # Persist score to PostgreSQL and publish events outside lock
        self._persist_and_publish(window, result)
        return result

    def _persist_and_publish(self, window: Window, res: Dict[str, Any]):
        """Persist window score to window_scores and broadcast event."""
        sql = """
            INSERT INTO window_scores (
                ts, hst_score, rule_score, score, threshold, is_anomaly, warmup, features, log_count, error_count, new_templates
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s
            )
            ON CONFLICT (ts) DO UPDATE SET
                hst_score = EXCLUDED.hst_score,
                rule_score = EXCLUDED.rule_score,
                score = EXCLUDED.score,
                threshold = EXCLUDED.threshold,
                is_anomaly = EXCLUDED.is_anomaly,
                warmup = EXCLUDED.warmup,
                features = EXCLUDED.features,
                log_count = EXCLUDED.log_count,
                error_count = EXCLUDED.error_count,
                new_templates = EXCLUDED.new_templates;
        """
        try:
            execute(
                sql,
                (
                    res["ts"],
                    res["hst_score"],
                    res["rule_score"],
                    res["score"],
                    res["threshold"],
                    res["is_anomaly"],
                    res["warmup"],
                    json.dumps(res["features"]),
                    res["log_count"],
                    res["error_count"],
                    res["new_templates"],
                ),
            )
            increment_counter("windows_scored", 1)
        except Exception as e:
            logger.error("Failed to persist window score: %s", e)

        try:
            publish("window_score", {
                "ts": res["ts"].isoformat(),
                "score": res["score"],
                "hst_score": res["hst_score"],
                "rule_score": res["rule_score"],
                "threshold": res["threshold"],
                "is_anomaly": res["is_anomaly"],
                "warmup": res["warmup"],
                "log_count": res["log_count"],
                "error_count": res["error_count"],
            })
        except Exception as e:
            logger.error("Failed to publish window_score event: %s", e)
