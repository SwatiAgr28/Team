# Phase 7: Evidence investigation tools unit tests
from datetime import datetime, timezone, timedelta
import json
import pytest

from app.agent.tools import (
    MAX_OUTPUT_BYTES,
    _truncate_output,
    execute_tool,
    get_db_stats,
    get_endpoint_health,
    get_incident_overview,
    get_log_samples,
    get_recent_changes,
    get_system_metrics,
    get_tcp_stats,
    get_template_trends,
    submit_root_cause,
)
from app.db import execute, fetch_one, init_pool


@pytest.fixture(scope="module", autouse=True)
def setup_db_and_incident():
    init_pool()
    # Seed a sample incident and related logs/metrics
    now = datetime.now(timezone.utc)
    t_start = now - timedelta(minutes=5)

    sql = """
        INSERT INTO incidents (
            id, started_at, ended_at, status, severity, peak_score,
            anomalous_windows, error_count, title, summary, rca_status
        ) VALUES (
            99999, %s, %s, 'resolved', 'high', 0.88, 5, 12,
            'Test Phase 7 Incident', '{"signals": ["latency"]}', 'none'
        ) ON CONFLICT (id) DO UPDATE SET
            started_at = EXCLUDED.started_at,
            ended_at = EXCLUDED.ended_at,
            severity = EXCLUDED.severity,
            summary = EXCLUDED.summary;
    """
    execute(sql, (t_start, now))

    # Seed sample log
    execute(
        """
        INSERT INTO logs (ts, level, service, message, template_id, method, path, status, latency_ms)
        VALUES (%s, 'ERROR', 'shop', 'Test Error message', 1, 'POST', '/checkout', 500, 250);
        """,
        (now - timedelta(minutes=2),),
    )

    # Seed sample change
    execute(
        "INSERT INTO changes (ts, text) VALUES (%s, 'deploy v1.4.2 released (checkout refactor)');",
        (now - timedelta(minutes=4),),
    )

    yield 99999

    # Cleanup
    execute("DELETE FROM incidents WHERE id = 99999;")
    execute("DELETE FROM changes WHERE text LIKE '%checkout refactor%';")


class TestEvidenceTools:
    def test_output_truncation(self):
        huge_data = {"key": "x" * 5000}
        out = _truncate_output(huge_data)
        assert len(out.encode("utf-8")) <= MAX_OUTPUT_BYTES
        assert out.endswith("... [truncated]")

    def test_get_incident_overview(self, setup_db_and_incident):
        inc_id = setup_db_and_incident
        res = get_incident_overview(inc_id)
        assert res["id"] == inc_id
        assert res["severity"] == "high"
        assert res["title"] == "Test Phase 7 Incident"
        assert res["peak_score"] == 0.88

    def test_get_log_samples(self, setup_db_and_incident):
        inc_id = setup_db_and_incident
        logs = get_log_samples(inc_id, limit=5)
        assert isinstance(logs, list)
        assert len(logs) >= 1
        assert "level" in logs[0]
        assert "message" in logs[0]

        # Test level filtering
        err_logs = get_log_samples(inc_id, level="ERROR", limit=5)
        assert isinstance(err_logs, list)
        assert len(err_logs) >= 1
        assert err_logs[0]["level"] == "ERROR"

    def test_get_template_trends(self, setup_db_and_incident):
        inc_id = setup_db_and_incident
        trends = get_template_trends(inc_id, top_n=5)
        assert isinstance(trends, list)
        if trends:
            assert "template_id" in trends[0]
            assert "observed_count" in trends[0]

    def test_get_system_metrics(self, setup_db_and_incident):
        inc_id = setup_db_and_incident
        metrics = get_system_metrics(inc_id)
        assert "pre_incident" in metrics
        assert "during_incident" in metrics

    def test_get_tcp_stats(self, setup_db_and_incident):
        inc_id = setup_db_and_incident
        stats = get_tcp_stats(inc_id)
        assert "before" in stats
        assert "during" in stats

    def test_get_db_stats(self, setup_db_and_incident):
        inc_id = setup_db_and_incident
        db_s = get_db_stats(inc_id)
        assert "before" in db_s
        assert "during" in db_s

    def test_get_recent_changes(self, setup_db_and_incident):
        inc_id = setup_db_and_incident
        changes = get_recent_changes(inc_id, minutes_before=60)
        assert isinstance(changes, list)
        assert len(changes) >= 1
        assert any("checkout refactor" in c["text"] for c in changes)

    def test_get_endpoint_health(self, setup_db_and_incident):
        inc_id = setup_db_and_incident
        endpoints = get_endpoint_health(inc_id)
        assert "during" in endpoints
        during = endpoints["during"]
        if "POST /checkout" in during:
            assert during["POST /checkout"]["errors"] >= 1

    def test_submit_root_cause_valid(self):
        payload = {
            "root_cause": "Test root cause statement.",
            "category": "bad_deployment",
            "confidence": 0.85,
            "summary": "Deployment v1.4.2 caused exceptions on checkout.",
            "evidence": [
                {"source": "changes", "observation": "Deploy released", "supports": "bad_deployment"},
                {"source": "logs", "observation": "NullPointer error", "supports": "bad_deployment"},
            ],
            "timeline": [{"ts": "2026-11-22T12:00:00Z", "event": "Deploy v1.4.2"}],
            "blast_radius": "POST /checkout",
            "ruled_out": ["cpu_saturation"],
            "remediation": [{"priority": 1, "action": "Rollback"}],
            "missing_information": [],
        }
        res = submit_root_cause(**payload)
        assert res["category"] == "bad_deployment"
        assert res["confidence"] == 0.85

    def test_execute_tool_wrapper(self, setup_db_and_incident):
        inc_id = setup_db_and_incident
        out = execute_tool("get_incident_overview", {"incident_id": inc_id})
        assert isinstance(out, str)
        assert "Test Phase 7 Incident" in out
        assert len(out.encode("utf-8")) <= MAX_OUTPUT_BYTES
