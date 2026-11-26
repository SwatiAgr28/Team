# Phase 5: Incident state machine unit tests
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
import pytest

from app.pipeline.incidents import (
    IncidentManager,
    calculate_severity_points,
    points_to_severity,
    max_severity,
)
from app.pipeline.windower import Window


def make_scored_window(
    ts: datetime,
    is_anomaly: bool = False,
    score: float = 0.0,
    error_count: int = 0,
    log_count: int = 80,
    http_5xx_rate: float = 0.0,
    p95_ms: float = 20.0,
    error_samples: list = None,
    endpoint_stats: dict = None,
) -> tuple[Window, dict]:
    """Helper to construct a mock Window and detector score_result."""
    w = Window(window_start=ts, window_end=ts + timedelta(seconds=10))
    w.log_count = log_count
    w.error_count = error_count
    w.http_count = log_count
    w.http_5xx_count = int(log_count * http_5xx_rate)
    w.p95_ms = p95_ms
    w.features = {
        "volume": min(1.0, log_count / 200.0),
        "error_rate": error_count / max(1, log_count),
        "http_5xx_rate": http_5xx_rate,
        "latency_p95": min(1.0, p95_ms / 5000.0),
    }
    w.error_samples = error_samples or []
    w.endpoint_stats = endpoint_stats or {}
    w.status_counts = {200: log_count - w.http_5xx_count}
    if w.http_5xx_count > 0:
        w.status_counts[500] = w.http_5xx_count

    score_result = {
        "ts": ts,
        "score": score,
        "hst_score": score,
        "rule_score": score,
        "threshold": 0.65,
        "is_anomaly": is_anomaly,
        "warmup": False,
        "log_count": log_count,
        "error_count": error_count,
        "new_templates": 0,
    }
    return w, score_result


@pytest.fixture
def manager():
    """Create IncidentManager with mocked DB operations for fast in-memory testing."""
    im = IncidentManager(open_min_anomalous=2, merge_gap_seconds=60, quiet_windows=6)
    im._db_insert_incident = MagicMock(return_value=101)
    im._db_attach_window = MagicMock()
    im._db_update_incident = MagicMock()
    im._db_close_incident = MagicMock()
    im._get_top_templates = MagicMock(return_value=[
        {
            "template_id": 1,
            "template": "GET /products 200 <MS>",
            "baseline_per_window": 60.0,
            "now_per_window": 55.0,
            "ratio": 0.92,
            "is_new": False,
        }
    ])
    im._get_recent_changes = MagicMock(return_value=[
        {"ts": "2026-11-14T09:55:00Z", "text": "deploy v1.4.2 released"}
    ])
    return im


def test_open_after_2_anomalous_windows(manager):
    """Verify incident opens only after OPEN_MIN_ANOMALOUS=2 anomalous windows within merge gap."""
    t0 = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)

    # Window 1: anomalous -> should buffer and NOT open yet
    w1, s1 = make_scored_window(t0, is_anomaly=True, score=0.85, error_count=10)
    res1 = manager.process_window(w1, s1)
    assert res1 is None
    assert manager.active_incident_id is None
    assert len(manager.pending_anomalous) == 1

    # Window 2: anomalous (10s later, within 60s) -> should open incident #101
    w2, s2 = make_scored_window(t0 + timedelta(seconds=10), is_anomaly=True, score=0.90, error_count=15)
    res2 = manager.process_window(w2, s2)
    assert res2 is not None
    assert res2["id"] == 101
    assert res2["status"] == "open"
    assert res2["anomalous_windows"] == 2
    assert res2["peak_score"] == 0.90
    assert res2["error_count"] == 25
    assert manager.active_incident_id == 101
    assert len(manager.pending_anomalous) == 0

    # Verify windows attached to DB
    assert manager._db_attach_window.call_count == 2


def test_merge_within_gap(manager):
    """Verify further anomalous windows within MERGE_GAP_SECONDS attach to open incident and update peak score."""
    t0 = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)

    # Open incident with 2 windows
    w1, s1 = make_scored_window(t0, is_anomaly=True, score=0.75, error_count=5)
    w2, s2 = make_scored_window(t0 + timedelta(seconds=10), is_anomaly=True, score=0.70, error_count=5)
    manager.process_window(w1, s1)
    manager.process_window(w2, s2)
    assert manager.active_incident_id == 101

    # Window 3: anomalous (within merge gap, higher score 0.95)
    w3, s3 = make_scored_window(t0 + timedelta(seconds=20), is_anomaly=True, score=0.95, error_count=20)
    res3 = manager.process_window(w3, s3)
    assert res3 is not None
    assert res3["id"] == 101
    assert res3["anomalous_windows"] == 3
    assert res3["peak_score"] == 0.95
    assert res3["error_count"] == 30
    assert manager._db_update_incident.call_count >= 1


def test_close_after_quiet_windows(manager):
    """Verify incident closes to resolved after QUIET_WINDOWS=6 consecutive non-anomalous windows."""
    t0 = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)

    # Open incident
    w1, s1 = make_scored_window(t0, is_anomaly=True, score=0.85, error_count=10)
    w2, s2 = make_scored_window(t0 + timedelta(seconds=10), is_anomaly=True, score=0.85, error_count=10)
    manager.process_window(w1, s1)
    manager.process_window(w2, s2)
    assert manager.active_incident_id == 101

    # Send 5 quiet windows -> should remain open
    for i in range(1, 6):
        wq, sq = make_scored_window(t0 + timedelta(seconds=10 + i*10), is_anomaly=False, score=0.0)
        res = manager.process_window(wq, sq)
        assert res is None
        assert manager.active_incident_id == 101
        assert manager.consecutive_quiet_windows == i

    # Send 6th quiet window -> must resolve and close
    w6, s6 = make_scored_window(t0 + timedelta(seconds=70), is_anomaly=False, score=0.0)
    res_close = manager.process_window(w6, s6)
    assert res_close is not None
    assert res_close["status"] == "resolved"
    assert res_close["id"] == 101
    assert manager.active_incident_id is None
    assert manager.last_closed_incident_id == 101
    assert manager._db_close_incident.call_count == 1


def test_reopen_within_gap(manager):
    """Verify an anomaly arriving within MERGE_GAP_SECONDS after closing reopens the same incident."""
    t0 = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)

    # 1. Open incident
    w1, s1 = make_scored_window(t0, is_anomaly=True, score=0.85, error_count=10)
    w2, s2 = make_scored_window(t0 + timedelta(seconds=10), is_anomaly=True, score=0.85, error_count=10)
    manager.process_window(w1, s1)
    manager.process_window(w2, s2)

    # 2. Close incident with 6 quiet windows (ends at t0 + 70s)
    for i in range(1, 7):
        wq, sq = make_scored_window(t0 + timedelta(seconds=10 + i*10), is_anomaly=False, score=0.0)
        manager.process_window(wq, sq)
    assert manager.active_incident_id is None
    assert manager.last_closed_incident_id == 101

    # 3. Anomaly arrives at t0 + 90s (20s after closing, within 60s merge gap)
    w_reopen, s_reopen = make_scored_window(t0 + timedelta(seconds=90), is_anomaly=True, score=0.88, error_count=8)
    res_reopen = manager.process_window(w_reopen, s_reopen)

    assert res_reopen is not None
    assert res_reopen["id"] == 101  # REOPEN SAME INCIDENT
    assert res_reopen["status"] == "open"
    assert res_reopen["anomalous_windows"] == 3
    assert manager.active_incident_id == 101
    assert manager.last_closed_incident_id is None


def test_severity_mapping_and_monotonicity():
    """Verify points mapping and monotonicity (severity never decreases while open)."""
    # 1. Points mapping
    # peak_score >= 0.8 (2) -> medium
    pts1 = calculate_severity_points(peak_score=0.85, anomalous_windows=2, error_count=5, max_http_5xx_rate=0.1)
    assert pts1 == 2
    assert points_to_severity(pts1) == "medium"

    # peak_score >= 0.8 (2) + anomalous_windows >= 3 (1) -> 3 (high)
    pts2 = calculate_severity_points(peak_score=0.85, anomalous_windows=3, error_count=5, max_http_5xx_rate=0.1)
    assert pts2 == 3
    assert points_to_severity(pts2) == "high"

    # peak_score >= 0.8 (2) + anomalous_windows >= 3 (1) + error_count >= 20 (1) -> 4 (critical)
    pts3 = calculate_severity_points(peak_score=0.85, anomalous_windows=3, error_count=25, max_http_5xx_rate=0.1)
    assert pts3 == 4
    assert points_to_severity(pts3) == "critical"

    # peak_score < 0.8 (1) -> low
    pts_low = calculate_severity_points(peak_score=0.70, anomalous_windows=2, error_count=5, max_http_5xx_rate=0.1)
    assert pts_low == 1
    assert points_to_severity(pts_low) == "low"

    # 2. Monotonicity: never decrease while open
    assert max_severity("critical", "low") == "critical"
    assert max_severity("high", "medium") == "high"
    assert max_severity("medium", "high") == "high"
    assert max_severity("low", "medium") == "medium"


def test_summary_contents(manager):
    """Verify summary JSON structure, error samples, top templates, affected endpoints, and title generation."""
    t0 = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)

    errs = ["NullPointer in CheckoutHandler order_id=101", "POST /checkout 500 12ms user=1", "db error: PoolTimeout"]
    ep_stats = {
        "POST /checkout": {"count": 20, "errors": 12, "latencies": [12, 15, 20]},
        "GET /products": {"count": 60, "errors": 0, "latencies": [10, 11, 12]},
    }

    w1, s1 = make_scored_window(
        t0, is_anomaly=True, score=0.92, error_count=12, http_5xx_rate=0.6,
        error_samples=errs[:2], endpoint_stats=ep_stats
    )
    w2, s2 = make_scored_window(
        t0 + timedelta(seconds=10), is_anomaly=True, score=0.94, error_count=12, http_5xx_rate=0.6,
        error_samples=errs, endpoint_stats=ep_stats
    )

    manager.process_window(w1, s1)
    opened = manager.process_window(w2, s2)

    # Title must identify dominant endpoint
    assert "POST /checkout" in opened["title"]
    assert opened["title"] == "Error spike on POST /checkout"

    # Summary JSON fields
    summary = opened["summary"]
    assert "window_start" in summary
    assert "window_end" in summary
    assert "top_templates" in summary
    assert "error_samples" in summary
    assert "affected_endpoints" in summary
    assert "status_breakdown" in summary
    assert "change_events" in summary
    assert "signals" in summary

    # Error samples capped at 3 distinct messages
    assert len(summary["error_samples"]) <= 3
    assert "NullPointer in CheckoutHandler order_id=101" in summary["error_samples"]

    # Affected endpoints contains POST /checkout with error_rate
    chk_ep = next((ep for ep in summary["affected_endpoints"] if "checkout" in ep["path"]), None)
    assert chk_ep is not None
    assert chk_ep["error_rate"] > 0.0


def test_isolated_anomaly_expires_without_opening(manager):
    """Verify single isolated anomaly does not open incident if next anomaly arrives outside merge gap."""
    t0 = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)

    # Anomaly 1 at t=0
    w1, s1 = make_scored_window(t0, is_anomaly=True, score=0.85)
    manager.process_window(w1, s1)
    assert manager.active_incident_id is None

    # Anomaly 2 at t=70s (greater than 60s MERGE_GAP_SECONDS)
    w2, s2 = make_scored_window(t0 + timedelta(seconds=70), is_anomaly=True, score=0.85)
    res2 = manager.process_window(w2, s2)

    # W1 expired, so W2 is only 1 pending anomaly -> no incident opened
    assert res2 is None
    assert manager.active_incident_id is None
    assert len(manager.pending_anomalous) == 1


def test_title_latency_dominant(manager):
    """Verify title reflects latency anomaly when latency is the dominant signal."""
    t0 = datetime(2026, 11, 14, 10, 0, 0, tzinfo=timezone.utc)

    # GET /products has elevated latency (p95 ~2400ms) with secondary pool timeout errors (10/60)
    # POST /checkout has normal fast latency and low errors (2/20)
    ep_stats = {
        "GET /products": {"count": 60, "errors": 10, "latencies": [2100, 2300, 2400, 2500, 2600]},
        "POST /checkout": {"count": 20, "errors": 2, "latencies": [10, 15, 20]},
    }

    w1, s1 = make_scored_window(
        t0, is_anomaly=True, score=0.95, error_count=12, p95_ms=2400.0,
        endpoint_stats=ep_stats
    )
    w2, s2 = make_scored_window(
        t0 + timedelta(seconds=10), is_anomaly=True, score=0.95, error_count=12, p95_ms=2400.0,
        endpoint_stats=ep_stats
    )

    manager.process_window(w1, s1)
    opened = manager.process_window(w2, s2)

    assert opened is not None
    assert opened["title"] == "Latency anomaly on GET /products"

