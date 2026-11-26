# Phase 7: RCA trigger policy and lifecycle manager (Sections 8.5 & 9)
from datetime import datetime, timezone
import logging
import threading
import time
from typing import Any, Dict, Optional, Tuple

from app.agent.llm_client import run_rca
from app.agent.schema import RootCauseResult
from app.config import settings
from app.db import execute, fetch_one

logger = logging.getLogger("copilot.agent.rca")

SEVERITY_ORDER = {
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


class RCAPolicyManager:
    """Manages RCA trigger policy, severity thresholds, automatic re-runs, and cooldowns."""

    def __init__(self, cooldown_seconds: float = 60.0):
        self.cooldown_seconds = cooldown_seconds
        self.last_call_time: float = 0.0
        self._lock = threading.Lock()
        # Track auto run counts and baseline severity per incident:
        # {incident_id: {"runs": int, "severity_at_last_run": str}}
        self._history: Dict[int, Dict[str, Any]] = {}

    def can_trigger(
        self,
        incident_id: int,
        severity: str,
        anomalous_windows: int,
        rca_status: str,
        rca_min_severity: Optional[str] = None,
        is_manual: bool = False,
        current_time: Optional[float] = None,
    ) -> Tuple[bool, str]:
        """Evaluate if an incident qualifies for an RCA run under Section 8.5 policy."""
        now = current_time if current_time is not None else time.time()
        min_sev = (rca_min_severity or settings.rca_min_severity).lower()

        # 1. Manual triggers bypass threshold, window limits, and cooldown
        if is_manual:
            return True, "Manual trigger approved"

        # 2. Check running status
        if rca_status in ("running", "queued"):
            return False, f"RCA already in progress (status={rca_status})"

        # 3. Check severity threshold (e.g. medium, high, critical)
        sev_rank = SEVERITY_ORDER.get(severity.lower(), 1)
        min_rank = SEVERITY_ORDER.get(min_sev, 2)
        if sev_rank < min_rank:
            return False, f"Severity '{severity}' below minimum threshold '{min_sev}'"

        # 4. Check anomalous window count (minimum 3 anomalous windows)
        if anomalous_windows < 3:
            return False, f"Anomalous windows ({anomalous_windows}) < 3 required"

        # 5. Check run counts and escalation re-run rules
        with self._lock:
            info = self._history.get(incident_id, {"runs": 0, "severity_at_last_run": None})
            runs = info["runs"]
            last_sev = info["severity_at_last_run"]

            if runs == 0:
                if rca_status != "none" and rca_status != "skipped":
                    return False, f"Incident already processed (status={rca_status})"
            elif runs == 1:
                # Re-run only if severity escalated by at least 1 level following completed RCA
                if rca_status != "done":
                    return False, "Previous RCA not completed"
                last_rank = SEVERITY_ORDER.get(last_sev.lower(), 1) if last_sev else 1
                if sev_rank <= last_rank:
                    return False, f"Severity did not escalate (current={severity}, last={last_sev})"
            else:
                return False, f"Maximum automatic RCA runs (2) reached for incident {incident_id}"

            # 6. Check global 60-second cooldown
            elapsed = now - self.last_call_time
            if elapsed < self.cooldown_seconds:
                return False, f"Global cooldown active: {round(self.cooldown_seconds - elapsed, 1)}s remaining"

        return True, "Trigger conditions satisfied"

    def mark_incident_skipped(self, incident_id: int):
        """Mark an incident rca_status as 'skipped' if below threshold upon closing/evaluation."""
        execute(
            "UPDATE incidents SET rca_status = 'skipped' WHERE id = %s AND rca_status = 'none';",
            (incident_id,),
        )
        logger.info("Marked incident %d rca_status as 'skipped'", incident_id)

    def trigger_rca(
        self,
        incident_id: int,
        severity: str,
        is_manual: bool = False,
    ) -> Optional[RootCauseResult]:
        """Execute an RCA run for the incident if permitted, updating history and cooldown."""
        with self._lock:
            self.last_call_time = time.time()
            if incident_id not in self._history:
                self._history[incident_id] = {"runs": 1, "severity_at_last_run": severity}
            else:
                self._history[incident_id]["runs"] += 1
                self._history[incident_id]["severity_at_last_run"] = severity

        # Update status to running
        execute("UPDATE incidents SET rca_status = 'running' WHERE id = %s;", (incident_id,))

        try:
            result = run_rca(incident_id)
            return result
        except Exception as e:
            logger.error("RCA execution failed for incident %d: %s", incident_id, e)
            execute("UPDATE incidents SET rca_status = 'failed' WHERE id = %s;", (incident_id,))
            return None


# Global instance
rca_policy_manager = RCAPolicyManager(cooldown_seconds=60.0)
