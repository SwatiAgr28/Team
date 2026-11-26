# Phase 4: Half-Space Trees detector unit tests
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
import pytest

from app.pipeline.baseline import BaselineTracker
from app.pipeline.detector import AnomalyDetector
from app.pipeline.windower import Window


def make_window(window_start: datetime, error_rate: float = 0.0, volume: float = 0.5, p95_ms: float = 20.0, http_5xx_rate: float = 0.0) -> Window:
    w = Window(window_start=window_start, window_end=window_start + timedelta(seconds=10))
    w.log_count = int(volume * 100)
    w.error_count = int(w.log_count * error_rate)
    w.http_count = w.log_count
    w.http_5xx_count = int(w.http_count * http_5xx_rate)
    w.p95_ms = p95_ms
    w.template_counts = {1: int(w.log_count * 0.75), 2: int(w.log_count * 0.25)}
    w.compute_features()
    return w


@pytest.fixture
def detector():
    tracker = BaselineTracker()
    # Mock database writes so unit tests run in memory without DB requirement
    det = AnomalyDetector(warmup_windows=5, min_threshold=0.65, baseline_tracker=tracker)
    det._persist_and_publish = MagicMock()
    return det


def test_warmup_learns_without_alerts(detector):
    """Verify warm-up windows only learn, set warmup=True, and never flag anomalies."""
    t0 = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)
    
    # Send 5 windows during warmup (warmup_windows=5)
    for i in range(5):
        w = make_window(t0 + timedelta(seconds=i*10), error_rate=0.5)  # even with errors
        res = detector.score_window(w)
        assert res["warmup"] is True
        assert res["is_anomaly"] is False
        assert detector.is_warming_up is (i < 4)

    assert detector.windows_scored == 5
    assert detector.state == "ready"
    assert detector.warmup_progress == 1.0


def test_synthetic_spike_after_warmup_exceeds_threshold(detector):
    """Verify a synthetic spike in error_rate after warm-up triggers an anomaly."""
    t0 = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)

    # 1. Warm up with 5 healthy windows
    for i in range(5):
        w = make_window(t0 + timedelta(seconds=i*10), error_rate=0.0, volume=0.5)
        detector.score_window(w)

    assert not detector.is_warming_up

    # 2. Healthy window after warm-up should not trigger anomaly
    w_healthy = make_window(t0 + timedelta(seconds=50), error_rate=0.0, volume=0.5)
    res_healthy = detector.score_window(w_healthy)
    assert res_healthy["is_anomaly"] is False
    assert res_healthy["score"] < res_healthy["threshold"]

    # 3. Anomaly window with 80% errors
    w_spike = make_window(t0 + timedelta(seconds=60), error_rate=0.8, volume=0.5)
    res_spike = detector.score_window(w_spike)
    assert res_spike["is_anomaly"] is True
    assert res_spike["score"] >= res_spike["threshold"]
    assert res_spike["score"] >= 0.8  # rule_score = min(0.8*2, 1) = 1.0


def test_threshold_adapts(detector):
    """Verify adaptive threshold calculation scales with non-anomalous scores and matches exact formula."""
    import statistics

    # 1. Seed non-anomalous scores with low mean: threshold clamped by MIN_THRESHOLD
    detector.non_anomalous_scores.clear()
    detector.non_anomalous_scores.extend([0.05] * 20)
    thresh_low = detector.calculate_adaptive_threshold()
    assert thresh_low == 0.65  # clamped by MIN_THRESHOLD

    # 2. Seed non-anomalous scores with high mean and variance: adapts above MIN_THRESHOLD
    scores = [0.3, 0.4, 0.5, 0.6, 0.7] * 4
    detector.non_anomalous_scores.clear()
    detector.non_anomalous_scores.extend(scores)
    thresh_high = detector.calculate_adaptive_threshold()
    expected_formula = max(0.65, round(statistics.mean(scores) + 3.0 * statistics.stdev(scores), 4))
    assert thresh_high == expected_formula
    assert thresh_high > 0.65  # strictly above MIN_THRESHOLD


def test_anti_poisoning(detector):
    """Verify anomalous windows are excluded from HST learning and non-anomalous history."""
    t0 = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)

    # Warm up
    for i in range(5):
        detector.score_window(make_window(t0 + timedelta(seconds=i*10), error_rate=0.0))

    initial_learned_count = len(detector.non_anomalous_scores)

    # Injected anomaly spike
    w_spike = make_window(t0 + timedelta(seconds=50), error_rate=0.9)
    res = detector.score_window(w_spike)
    assert res["is_anomaly"] is True

    # Non-anomalous history must NOT include the anomalous score
    assert len(detector.non_anomalous_scores) == initial_learned_count


def test_detector_reset(detector):
    """Verify detector reset clears state, model, and restarts warm-up."""
    t0 = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)
    for i in range(10):
        detector.score_window(make_window(t0 + timedelta(seconds=i*10), error_rate=0.0))

    assert detector.state == "ready"
    assert detector.windows_scored == 10

    detector.reset()

    assert detector.state == "warming_up"
    assert detector.windows_scored == 0
    assert detector.warmup_progress == 0.0
    assert len(detector.non_anomalous_scores) == 0
