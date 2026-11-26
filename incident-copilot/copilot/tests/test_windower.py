# Phase 4: Windower and feature vector unit tests
from datetime import datetime, timedelta, timezone
import pytest

from app.models import ParsedLog
from app.pipeline.windower import Window, Windower


def make_parsed_log(ts_str: str, template_id: int = 1, level: str = "INFO", latency_ms: int = 10, is_new: bool = False, status: int = 200) -> ParsedLog:
    dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    return ParsedLog(
        raw_line=f"{ts_str} {level} shop GET /products {status} {latency_ms}ms user=1",
        ts=dt,
        level=level,
        service="shop",
        message=f"GET /products {status} {latency_ms}ms user=1",
        template_id=template_id,
        template="GET /products <NUM> <MS> user=<ID>",
        is_new_template=is_new,
        method="GET",
        path="/products",
        status=status,
        latency_ms=latency_ms,
    )


def test_window_alignment():
    """Verify timestamps align to fixed 10-second wall-clock boundaries."""
    windower = Windower(window_seconds=10)
    
    dt1 = datetime(2026, 11, 14, 10, 0, 3, tzinfo=timezone.utc)
    dt2 = datetime(2026, 11, 14, 10, 0, 9, tzinfo=timezone.utc)
    dt3 = datetime(2026, 11, 14, 10, 0, 10, tzinfo=timezone.utc)

    epoch1 = windower.get_window_start_epoch(dt1)
    epoch2 = windower.get_window_start_epoch(dt2)
    epoch3 = windower.get_window_start_epoch(dt3)

    assert epoch1 == epoch2
    assert epoch3 == epoch1 + 10


def test_feature_values_clipped_to_0_1():
    """Verify all 40 features are strictly within [0.0, 1.0]."""
    start_dt = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)
    end_dt = start_dt + timedelta(seconds=10)
    win = Window(window_start=start_dt, window_end=end_dt)

    # Populate with high volumes and errors
    win.log_count = 500  # greater than volume_cap 200
    win.error_count = 500
    win.http_count = 500
    win.http_5xx_count = 500
    win.latencies = [15000] * 500  # greater than 5000ms
    win.new_templates = 20  # greater than 5
    win.template_counts = {i: 15 for i in range(50)}  # greater than 20

    feats = win.compute_features(volume_cap=200)

    assert len(feats) == 39  # b0..b31 (32) + 7 scalar features
    for k, v in feats.items():
        assert 0.0 <= v <= 1.0, f"Feature {k} with value {v} outside [0, 1]"
        assert not isinstance(v, bool)

    # All clipped metrics should be 1.0
    assert feats["volume"] == 1.0
    assert feats["error_rate"] == 1.0
    assert feats["http_5xx_rate"] == 1.0
    assert feats["latency_p95"] == 1.0
    assert feats["new_templates"] == 1.0
    assert feats["distinct_templates"] == 1.0


def test_bucket_hashing():
    """Verify template IDs map correctly to b0..b31 buckets (template_id % 32)."""
    start_dt = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)
    end_dt = start_dt + timedelta(seconds=10)
    win = Window(window_start=start_dt, window_end=end_dt)

    # Template 3 -> b3, Template 35 -> b3 (35 % 32 = 3)
    win.log_count = 10
    win.template_counts = {3: 4, 35: 6}
    feats = win.compute_features(volume_cap=200)

    # Bucket 3 should have (4 + 6) / 10 = 1.0
    assert feats["b3"] == 1.0
    # Other buckets should be 0.0
    assert feats["b0"] == 0.0
    assert feats["b1"] == 0.0
    assert feats["b31"] == 0.0


def test_p95_computation():
    """Verify 95th percentile latency calculation."""
    start_dt = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)
    end_dt = start_dt + timedelta(seconds=10)
    win = Window(window_start=start_dt, window_end=end_dt)

    win.log_count = 100
    win.http_count = 100
    # 100 latencies: 1 to 100
    win.latencies = list(range(1, 101))
    feats = win.compute_features(volume_cap=200)

    # 95th percentile of 1..100 is ~95.05ms
    assert 94.0 <= win.p95_ms <= 96.0
    assert feats["latency_p95"] == round(win.p95_ms / 5000.0, 6)


def test_grace_period_and_empty_windows():
    """Verify windows close after grace period and empty windows are emitted for gaps."""
    emitted = []
    windower = Windower(
        window_seconds=10,
        grace_seconds=2.0,
        volume_cap=200,
        on_window_closed=lambda w: emitted.append(w),
    )

    t0 = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)
    
    # Add log in window [10:00:00, 10:00:10)
    log1 = make_parsed_log("2026-11-14T10:00:05.000Z")
    windower.add_log(log1)

    # At 10:00:11 (window_end + 1s < grace 2s), window should NOT close yet
    closed_at_11 = windower.flush_eligible_windows(now_utc=t0 + timedelta(seconds=11))
    assert len(closed_at_11) == 0

    # At 10:00:13 (window_end + 3s > grace 2s), window [10:00:00, 10:00:10) should close
    closed_at_13 = windower.flush_eligible_windows(now_utc=t0 + timedelta(seconds=13))
    assert len(closed_at_13) == 1
    assert closed_at_13[0].log_count == 1
    assert closed_at_13[0].window_start == t0

    # Fast forward to 10:00:43 (skipping windows 10:00:10, 10:00:20, 10:00:30)
    # Empty windows must be emitted for each gap
    closed_at_43 = windower.flush_eligible_windows(now_utc=t0 + timedelta(seconds=43))
    assert len(closed_at_43) == 3
    for w in closed_at_43:
        assert w.log_count == 0
        assert w.features["volume"] == 0.0

    assert len(emitted) == 4
