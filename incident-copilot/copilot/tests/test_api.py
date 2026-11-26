# Phase 8: REST API endpoints unit and integration test suite
from datetime import datetime, timezone, timedelta
from fastapi.testclient import TestClient
import pytest

from app.config import settings, INPUT_TOKEN_PRICE_USD, OUTPUT_TOKEN_PRICE_USD
from app.db import execute, fetch_one, init_pool
from app.main import app

client = TestClient(app)


@pytest.fixture(scope="module", autouse=True)
def setup_db_for_api():
    init_pool()
    now = datetime.now(timezone.utc)
    # Seed an incident for analysis and query tests
    execute(
        """
        INSERT INTO incidents (id, started_at, status, severity, peak_score, anomalous_windows, error_count, title, rca_status)
        VALUES (77777, %s, 'open', 'high', 0.90, 4, 15, 'API Test Incident', 'none')
        ON CONFLICT (id) DO UPDATE SET rca_status = 'none', status = 'open';
        """,
        (now - timedelta(minutes=5),),
    )

    yield 77777

    execute("DELETE FROM incidents WHERE id = 77777;")
    execute("DELETE FROM rca_steps WHERE incident_id = 77777;")
    execute("DELETE FROM llm_usage WHERE incident_id = 77777;")
    execute("UPDATE app_counters SET value = (SELECT count(*) FROM llm_usage WHERE mode IN ('live', 'cached')) WHERE key = 'llm_calls';")


# 1. Health & Stats
def test_get_health():
    for endpoint in ("/api/health", "/health"):
        res = client.get(endpoint)
        assert res.status_code == 200
        data = res.json()
        assert "ok" in data
        assert "db" in data
        assert "collector" in data
        assert "detector" in data
        assert "sampler" in data
        assert "llm_mode" in data
        assert "version" in data


def test_get_stats():
    res = client.get("/api/stats?minutes=15")
    assert res.status_code == 200
    data = res.json()
    assert data["minutes"] == 15
    assert "counts_by_level" in data
    assert "log_counts_per_minute" in data
    assert "logs_processed" in data
    assert "windows_scored" in data

    # Test query validation
    bad_res = client.get("/api/stats?minutes=0")
    assert bad_res.status_code == 422
    assert "error" in bad_res.json()


# 2. Savings
def test_get_savings_endpoint():
    response = client.get("/api/savings")
    assert response.status_code == 200
    data = response.json()

    expected_keys = [
        "logs_processed",
        "llm_calls",
        "windows_scored",
        "incidents_opened",
        "incidents_analyzed",
        "incidents_skipped",
        "naive_llm_calls",
        "naive_batched_calls",
        "reduction_vs_per_log_pct",
        "tokens_in",
        "tokens_out",
        "est_cost_usd",
        "est_naive_cost_usd",
    ]
    for key in expected_keys:
        assert key in data, f"Missing key '{key}' in /api/savings response"

    assert data["naive_llm_calls"] == data["logs_processed"]
    assert isinstance(data["reduction_vs_per_log_pct"], (int, float))
    assert data["est_cost_usd"] >= 0.0
    assert data["est_naive_cost_usd"] >= 0.0


# 3. Scores
def test_get_scores():
    res = client.get("/api/scores?minutes=30")
    assert res.status_code == 200
    data = res.json()
    assert "minutes" in data
    assert "scores" in data
    assert isinstance(data["scores"], list)


# 4. Incidents List & Filtering
def test_list_incidents_pagination_and_filters(setup_db_for_api):
    inc_id = setup_db_for_api
    res = client.get("/api/incidents?limit=10&offset=0")
    assert res.status_code == 200
    data = res.json()
    assert "total" in data
    assert "limit" in data
    assert "offset" in data
    assert "items" in data
    assert data["total"] >= 1
    found = any(item["id"] == inc_id for item in data["items"])
    assert found

    # Filter by status
    res_open = client.get("/api/incidents?status=open")
    assert res_open.status_code == 200
    assert all(item["status"] == "open" for item in res_open.json()["items"])

    # Filter by severity
    res_sev = client.get("/api/incidents?severity=high")
    assert res_sev.status_code == 200
    assert all(item["severity"] == "high" for item in res_sev.json()["items"])


# 5. Incident Details, Steps, Metrics & Logs
def test_get_incident_detail(setup_db_for_api):
    inc_id = setup_db_for_api
    res = client.get(f"/api/incidents/{inc_id}")
    assert res.status_code == 200
    data = res.json()
    assert data["id"] == inc_id
    assert "status" in data
    assert "severity" in data
    assert "windows" in data

    # 404 test
    res_404 = client.get("/api/incidents/9999999")
    assert res_404.status_code == 404
    assert res_404.json()["error"]["code"] == "NOT_FOUND"


def test_get_incident_metrics(setup_db_for_api):
    inc_id = setup_db_for_api
    res = client.get(f"/api/incidents/{inc_id}/metrics")
    assert res.status_code == 200
    data = res.json()
    assert data["incident_id"] == inc_id
    assert "demo_app" in data
    assert "copilot_host" in data
    assert "db" in data
    assert "tcp" in data


def test_get_incident_logs(setup_db_for_api):
    inc_id = setup_db_for_api
    res = client.get(f"/api/incidents/{inc_id}/logs?limit=10")
    assert res.status_code == 200
    data = res.json()
    assert data["incident_id"] == inc_id
    assert "logs" in data
    assert "total" in data


def test_analyze_and_resolve_incident(setup_db_for_api):
    inc_id = setup_db_for_api
    # Trigger RCA
    res = client.post(f"/api/incidents/{inc_id}/analyze")
    assert res.status_code == 202
    data = res.json()
    assert data["status"] == "done"
    assert data["incident_id"] == inc_id
    assert "rca" in data

    # Steps endpoint
    res_steps = client.get(f"/api/incidents/{inc_id}/steps")
    assert res_steps.status_code == 200
    steps = res_steps.json()
    assert len(steps) >= 1

    # Resolve incident
    res_resolve = client.post(f"/api/incidents/{inc_id}/resolve")
    assert res_resolve.status_code == 200
    res_json = res_resolve.json()
    assert res_json["status"] == "resolved"
    assert res_json["incident"]["status"] == "resolved"

    # Resolving again should return 400
    res_again = client.post(f"/api/incidents/{inc_id}/resolve")
    assert res_again.status_code == 400
    assert res_again.json()["error"]["code"] == "BAD_REQUEST"


# 6. Logs Search & Templates
def test_search_logs():
    res = client.get("/api/logs?limit=25")
    assert res.status_code == 200
    data = res.json()
    assert "total" in data
    assert "items" in data
    assert len(data["items"]) <= 25

    # Filter with q
    res_q = client.get("/api/logs?q=HTTP&limit=5")
    assert res_q.status_code == 200


def test_list_templates():
    for sort_mode in ("count", "recent", "new"):
        res = client.get(f"/api/templates?limit=10&sort={sort_mode}")
        assert res.status_code == 200
        data = res.json()
        assert "total" in data
        assert "items" in data
        if data["items"]:
            assert "template" in data["items"][0]
            assert "is_new" in data["items"][0]


# 7. Metrics Latest, Series & Changes
def test_metrics_latest_and_series():
    for endpoint in ("/api/metrics/latest", "/metrics/latest"):
        res = client.get(endpoint)
        assert res.status_code == 200
        data = res.json()
        assert "demo_app" in data
        assert "copilot_host" in data
        assert "db" in data

    res_series = client.get("/api/metrics/series?minutes=20")
    assert res_series.status_code == 200
    data = res_series.json()
    assert data["minutes"] == 20
    assert "demo_app" in data
    assert "copilot_host" in data
    assert "db" in data


def test_get_changes():
    res = client.get("/api/changes?minutes=60")
    assert res.status_code == 200
    data = res.json()
    assert "minutes" in data
    assert "changes" in data
    assert isinstance(data["changes"], list)


# 8. Fault Proxy Endpoints
def test_faults_list_and_toggle():
    res = client.get("/api/faults")
    # In test container, demo_app is accessible or raises 502/503 if unreachable
    if res.status_code == 200:
        data = res.json()
        assert "faults" in data
        assert len(data["faults"]) == 6

        # Test toggle off on cpu
        res_toggle = client.post("/api/faults/cpu/off")
        assert res_toggle.status_code in (200, 502, 503)

    # Test invalid fault name rejection (allowlist validation)
    res_bad = client.post("/api/faults/unknown_fault/on")
    assert res_bad.status_code == 400
    assert res_bad.json()["error"]["code"] == "BAD_REQUEST"

    # Test invalid state rejection
    res_bad_state = client.post("/api/faults/cpu/invalid_state")
    assert res_bad_state.status_code == 400
    assert res_bad_state.json()["error"]["code"] == "BAD_REQUEST"


# 9. Settings GET & PATCH Validation
def test_settings_get_patch_validation():
    # GET settings
    res = client.get("/api/settings")
    assert res.status_code == 200
    data = res.json()["settings"]
    assert "min_threshold" in data
    assert "rca_min_severity" in data
    assert "llm_mode" in data
    assert "window_seconds" in data

    # Read-only window_seconds rejection
    res_readonly = client.patch("/api/settings", json={"window_seconds": 20})
    assert res_readonly.status_code == 400
    assert "read-only" in res_readonly.json()["error"]["message"]

    # Out-of-range min_threshold rejection
    res_bad_th = client.patch("/api/settings", json={"min_threshold": 1.5})
    assert res_bad_th.status_code == 400

    # Invalid severity rejection
    res_bad_sev = client.patch("/api/settings", json={"rca_min_severity": "super_critical"})
    assert res_bad_sev.status_code == 400

    # Valid PATCH
    res_valid = client.patch("/api/settings", json={"rca_min_severity": "high"})
    assert res_valid.status_code == 200
    assert res_valid.json()["settings"]["rca_min_severity"] == "high"

    # Reset back to medium
    client.patch("/api/settings", json={"rca_min_severity": "medium"})


# 10. Evaluation Endpoints
def test_evaluation_endpoints():
    res_latest = client.get("/api/evaluation/latest")
    assert res_latest.status_code == 200
    assert "status" in res_latest.json()

    res_status = client.get("/api/evaluation/status")
    assert res_status.status_code == 200
    assert "running" in res_status.json()

    # Trigger quick evaluation
    res_run = client.post("/api/evaluation/run", json={"mode": "quick"})
    assert res_run.status_code in (200, 202, 409)

    # Invalid mode validation
    res_bad_mode = client.post("/api/evaluation/run", json={"mode": "ultra"})
    assert res_bad_mode.status_code == 422


# 11. Detector Reset
def test_detector_reset():
    res = client.post("/api/detector/reset")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "reset"
    assert "detector" in data


# 12. Standard Error Envelope Validation
def test_standard_error_envelope():
    # 404
    r_404 = client.get("/api/incidents/88888888")
    assert r_404.status_code == 404
    err_404 = r_404.json()
    assert "error" in err_404
    assert err_404["error"]["code"] == "NOT_FOUND"
    assert isinstance(err_404["error"]["message"], str)

    # 422
    r_422 = client.get("/api/stats?minutes=not_an_int")
    assert r_422.status_code == 422
    err_422 = r_422.json()
    assert "error" in err_422
    assert err_422["error"]["code"] == "VALIDATION_ERROR"


# 13. Savings Counter Reconciliation Regression Test
def test_savings_counter_reconciliation_and_mock_fallback_no_increment():
    """Regression test: verify incidents_analyzed, incidents_skipped, and that mock/fallback never increments llm_calls."""
    now = datetime.now(timezone.utc)
    inc_mock = 77778
    inc_skip = 77779
    inc_cached = 77780

    try:
        # Seed test incidents
        execute(
            """
            INSERT INTO incidents (id, started_at, status, severity, peak_score, anomalous_windows, error_count, title, rca_status)
            VALUES (%s, %s, 'open', 'high', 0.90, 4, 15, 'Regression Test Mock', 'none'),
                   (%s, %s, 'open', 'low', 0.40, 1, 0, 'Regression Test Skip', 'none'),
                   (%s, %s, 'open', 'critical', 0.95, 5, 20, 'Regression Test Cached', 'none')
            ON CONFLICT (id) DO NOTHING;
            """,
            (inc_mock, now - timedelta(minutes=5), inc_skip, now - timedelta(minutes=5), inc_cached, now - timedelta(minutes=5)),
        )

        # Baseline savings
        base = client.get("/api/savings").json()
        base_analyzed = base["incidents_analyzed"]
        base_skipped = base["incidents_skipped"]
        base_llm_calls = base["llm_calls"]

        # 1. Analyze with mock/fallback -> incidents_analyzed +1, llm_calls must NOT increment
        orig_mode = settings.llm_mode
        settings.llm_mode = "mock"
        res_mock = client.post(f"/api/incidents/{inc_mock}/analyze")
        assert res_mock.status_code == 202

        after_mock = client.get("/api/savings").json()
        assert after_mock["incidents_analyzed"] == base_analyzed + 1
        assert after_mock["llm_calls"] == base_llm_calls, "Mock RCA must not increment llm_calls"

        # 2. Mark incident skipped -> incidents_skipped +1
        execute("UPDATE incidents SET rca_status = 'skipped' WHERE id = %s;", (inc_skip,))
        after_skip = client.get("/api/savings").json()
        assert after_skip["incidents_skipped"] == base_skipped + 1

        # 3. Analyze with cached mode -> incidents_analyzed +1, llm_calls MUST increment by 1
        settings.llm_mode = "cached"
        res_cached = client.post(f"/api/incidents/{inc_cached}/analyze")
        assert res_cached.status_code == 202

        after_cached = client.get("/api/savings").json()
        assert after_cached["incidents_analyzed"] == base_analyzed + 2
        assert after_cached["llm_calls"] == base_llm_calls + 1, "Cached RCA must increment llm_calls by 1"

        # 4. Token cost validation
        assert after_cached["tokens_in"] >= after_mock["tokens_in"] + 1200
        assert after_cached["tokens_out"] >= after_mock["tokens_out"] + 450
        expected_cost_delta = round((1200 * INPUT_TOKEN_PRICE_USD) + (450 * OUTPUT_TOKEN_PRICE_USD), 5)
        assert round(after_cached["est_cost_usd"] - after_mock["est_cost_usd"], 5) == expected_cost_delta

        # Restore setting
        settings.llm_mode = orig_mode

    finally:
        execute("DELETE FROM incidents WHERE id IN (%s, %s, %s);", (inc_mock, inc_skip, inc_cached))
        execute("DELETE FROM rca_steps WHERE incident_id IN (%s, %s, %s);", (inc_mock, inc_skip, inc_cached))
        execute("DELETE FROM llm_usage WHERE incident_id IN (%s, %s, %s);", (inc_mock, inc_skip, inc_cached))
        execute("UPDATE app_counters SET value = (SELECT count(*) FROM llm_usage WHERE mode IN ('live', 'cached')) WHERE key = 'llm_calls';")

    # Post-cleanup assertion: test cleanup must leave app_counters and llm_usage perfectly reconciled
    final_savings = client.get("/api/savings").json()
    qualifying_count = fetch_one("SELECT count(*) FROM llm_usage WHERE mode IN ('live', 'cached');")[0]
    app_counter_val = fetch_one("SELECT value FROM app_counters WHERE key = 'llm_calls';")[0]
    assert final_savings["llm_calls"] == qualifying_count
    assert app_counter_val == qualifying_count
    assert app_counter_val == base_llm_calls
