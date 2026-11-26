# Phase 7: RCA trigger policy unit tests (Sections 8.5 & 9)
import time
import pytest

from app.agent.rca import RCAPolicyManager, SEVERITY_ORDER
from app.db import execute, fetch_one, init_pool


@pytest.fixture(scope="module", autouse=True)
def setup_db():
    init_pool()


class TestRCAPolicy:
    def test_severity_ordering(self):
        assert SEVERITY_ORDER["low"] < SEVERITY_ORDER["medium"]
        assert SEVERITY_ORDER["medium"] < SEVERITY_ORDER["high"]
        assert SEVERITY_ORDER["high"] < SEVERITY_ORDER["critical"]

    def test_can_trigger_initial_run(self):
        manager = RCAPolicyManager(cooldown_seconds=60.0)

        # 1. Below severity threshold
        can, reason = manager.can_trigger(
            incident_id=1,
            severity="low",
            anomalous_windows=4,
            rca_status="none",
            rca_min_severity="medium",
        )
        assert can is False
        assert "below minimum threshold" in reason

        # 2. Insufficient anomalous windows (< 3)
        can, reason = manager.can_trigger(
            incident_id=1,
            severity="medium",
            anomalous_windows=2,
            rca_status="none",
            rca_min_severity="medium",
        )
        assert can is False
        assert "windows" in reason

        # 3. Valid initial trigger conditions
        can, reason = manager.can_trigger(
            incident_id=1,
            severity="medium",
            anomalous_windows=3,
            rca_status="none",
            rca_min_severity="medium",
        )
        assert can is True

    def test_cooldown_enforcement(self):
        manager = RCAPolicyManager(cooldown_seconds=60.0)
        manager.last_call_time = 1000.0

        # Attempt trigger within 60s cooldown (t = 1030)
        can, reason = manager.can_trigger(
            incident_id=2,
            severity="high",
            anomalous_windows=3,
            rca_status="none",
            current_time=1030.0,
        )
        assert can is False
        assert "cooldown active" in reason.lower()

        # Attempt trigger after 60s cooldown expires (t = 1061)
        can, reason = manager.can_trigger(
            incident_id=2,
            severity="high",
            anomalous_windows=3,
            rca_status="none",
            current_time=1061.0,
        )
        assert can is True

    def test_escalation_re_run_and_max_runs_limit(self):
        manager = RCAPolicyManager(cooldown_seconds=60.0)
        t = 1000.0

        # Run 1: medium severity
        can, _ = manager.can_trigger(
            incident_id=3,
            severity="medium",
            anomalous_windows=3,
            rca_status="none",
            current_time=t,
        )
        assert can is True

        # Simulate completed Run 1
        manager._history[3] = {"runs": 1, "severity_at_last_run": "medium"}
        manager.last_call_time = t

        # Next check: same severity (medium) -> should NOT re-run
        t += 70.0  # pass cooldown
        can, reason = manager.can_trigger(
            incident_id=3,
            severity="medium",
            anomalous_windows=5,
            rca_status="done",
            current_time=t,
        )
        assert can is False
        assert "did not escalate" in reason

        # Next check: escalated severity (critical) -> SHOULD re-run
        can, reason = manager.can_trigger(
            incident_id=3,
            severity="critical",
            anomalous_windows=6,
            rca_status="done",
            current_time=t,
        )
        assert can is True

        # Simulate completed Run 2
        manager._history[3] = {"runs": 2, "severity_at_last_run": "critical"}
        manager.last_call_time = t

        # Next check: maximum 2 automatic runs reached -> should NOT re-run
        t += 70.0
        can, reason = manager.can_trigger(
            incident_id=3,
            severity="critical",
            anomalous_windows=10,
            rca_status="done",
            current_time=t,
        )
        assert can is False
        assert "Maximum automatic RCA runs (2) reached" in reason

    def test_manual_trigger_bypasses_severity_and_windows(self):
        manager = RCAPolicyManager(cooldown_seconds=60.0)
        manager.last_call_time = 1000.0  # during cooldown
        # Even with low severity, 1 anomalous window, and active cooldown, manual trigger is approved
        can, reason = manager.can_trigger(
            incident_id=4,
            severity="low",
            anomalous_windows=1,
            rca_status="none",
            is_manual=True,
            current_time=1010.0,
        )
        assert can is True
        assert "Manual trigger approved" in reason

    def test_mark_incident_skipped(self):
        # Seed an incident with rca_status='none'
        sql = """
            INSERT INTO incidents (id, started_at, status, severity, rca_status)
            VALUES (88888, now(), 'resolved', 'low', 'none')
            ON CONFLICT (id) DO UPDATE SET rca_status = 'none';
        """
        execute(sql)

        manager = RCAPolicyManager()
        manager.mark_incident_skipped(88888)

        row = fetch_one("SELECT rca_status FROM incidents WHERE id = 88888;")
        assert row is not None
        assert row[0] == "skipped"

        # Cleanup
        execute("DELETE FROM incidents WHERE id = 88888;")
