import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
import psycopg

COPILOT_URL = "http://localhost:8000"
DEMO_APP_URL = "http://localhost:8001"
DB_URL = "postgresql://copilot:copilot@localhost:5433/copilot"


def api_get(url_path):
    with urllib.request.urlopen(f"{COPILOT_URL}{url_path}", timeout=5) as resp:
        return json.loads(resp.read().decode())


def api_post(url_path, payload=None):
    data = json.dumps(payload).encode() if payload else b""
    req = urllib.request.Request(
        f"{COPILOT_URL}{url_path}",
        data=data,
        headers={"Content-Type": "application/json"} if payload else {},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode())


def demo_post(url_path):
    req = urllib.request.Request(f"{DEMO_APP_URL}{url_path}", data=b"", method="POST")
    with urllib.request.urlopen(req, timeout=5) as resp:
        return json.loads(resp.read().decode())


def query_incidents():
    conn = psycopg.connect(DB_URL)
    with conn.cursor() as cur:
        cur.execute("""
            SELECT id, started_at, ended_at, status, severity, peak_score, anomalous_windows, error_count, title, summary, rca_status
            FROM incidents
            ORDER BY id ASC;
        """)
        rows = cur.fetchall()
    conn.close()
    return rows


def query_incident_windows(incident_id):
    conn = psycopg.connect(DB_URL)
    with conn.cursor() as cur:
        cur.execute("""
            SELECT incident_id, ts, score
            FROM incident_windows
            WHERE incident_id = %s
            ORDER BY ts ASC;
        """, (incident_id,))
        rows = cur.fetchall()
    conn.close()
    return rows


def clear_incidents_db():
    conn = psycopg.connect(DB_URL)
    with conn.cursor() as cur:
        cur.execute("DELETE FROM incident_windows;")
        cur.execute("DELETE FROM incidents;")
        cur.execute("UPDATE app_counters SET value = 0 WHERE key = 'incidents_opened';")
        conn.commit()
    conn.close()


def stop_all_faults():
    for f_name in ["cpu", "memleak", "pool_exhaust", "bad_deploy", "slow_db", "tcp_leak"]:
        try:
            demo_post(f"/_fault/{f_name}/off")
        except Exception:
            pass


def main():
    print("=" * 80)
    print("PHASE 5 VERIFICATION: INCIDENT MANAGER, SEVERITY & SUMMARIES")
    print("=" * 80)

    stop_all_faults()

    try:
        # Step 1: Detector readiness (confirm default 24 windows warm-up)
        print("\n--- STEP 1: DETECTOR READINESS (DEFAULT 24 WINDOWS WARM-UP) ---")
        settings = api_get("/api/settings")
        print(f"Runtime Settings: warmup_windows={settings.get('warmup_windows')}, min_threshold={settings.get('min_threshold')}, open_min_anomalous={settings.get('open_min_anomalous')}, merge_gap_seconds={settings.get('merge_gap_seconds')}, quiet_windows={settings.get('quiet_windows')}")
        assert settings.get("warmup_windows") == 24, "Default warmup_windows must be 24"
        assert settings.get("open_min_anomalous") == 2, "Default open_min_anomalous must be 2"
        assert settings.get("merge_gap_seconds") == 60, "Default merge_gap_seconds must be 60"
        assert settings.get("quiet_windows") == 6, "Default quiet_windows must be 6"

        h = api_get("/api/health")
        det = h["detector"]
        print(f"Current Detector state: {det['state']}, Warmup progress: {det['warmup_progress']} (scored: {det['windows_scored']}/24)")

        if det["state"] != "ready":
            print("Waiting for detector to complete default 24-window warm-up...")
            last_scored = -1
            while True:
                h = api_get("/api/health")
                det = h["detector"]
                cur_scored = det["windows_scored"]
                if cur_scored != last_scored:
                    last_scored = cur_scored
                    print(f"  [Warmup Progress] Windows scored: {cur_scored:2d}/24 | Progress: {int(det['warmup_progress']*100):3d}% | State: {det['state']}")
                if det["state"] == "ready" and cur_scored >= 24:
                    print("  -> Detector successfully transitioned to 'ready' after 24 windows!")
                    break
                time.sleep(2.0)

        print("Detector is READY. Initializing clean incident testing state...")
        clear_incidents_db()
        initial_incidents = query_incidents()
        print(f"Initial incidents in DB: {len(initial_incidents)}")
        assert len(initial_incidents) == 0

        # Step 2: Inject Fault 1 (pool_exhaust)
        print("\n--- STEP 2: FAULT INJECTION (pool_exhaust) & INCIDENT OPENING ---")
        print("Injecting fault: POST /_fault/pool_exhaust/on ...")
        demo_post("/_fault/pool_exhaust/on")
        t_inject = time.time()

        print("Waiting for OPEN_MIN_ANOMALOUS=2 anomalous windows to open incident...")
        opened_incident_data = None
        for i in range(12):  # up to 120s
            time.sleep(10.0)
            elapsed = time.time() - t_inject
            incidents = query_incidents()
            print(f"  [{int(elapsed):2d}s elapsed] Incidents in DB: {len(incidents)}")
            if len(incidents) > 0:
                opened_incident_data = incidents[0]
                print(f"  -> Incident opened! ID: {opened_incident_data[0]}, Status: {opened_incident_data[3]}, Title: '{opened_incident_data[8]}', Severity: {opened_incident_data[4]}")
                break

        assert opened_incident_data is not None, "FAIL: Incident did not open within timeout!"
        inc1_id = opened_incident_data[0]
        assert opened_incident_data[3] == "open", f"Status must be 'open', got {opened_incident_data[3]}"
        assert opened_incident_data[4] in ["medium", "high", "critical"], f"Severity should be >= medium, got {opened_incident_data[4]}"

        # Verify structured summary JSON
        summary = opened_incident_data[9]
        if isinstance(summary, str):
            summary = json.loads(summary)
        print("\nVerifying structured summary JSON fields:")
        for field in ["window_start", "window_end", "top_templates", "error_samples", "affected_endpoints", "status_breakdown", "change_events", "signals"]:
            assert field in summary, f"Summary missing field: {field}"
            val = summary[field]
            preview = f"{len(val)} items" if isinstance(val, (list, dict)) else str(val)
            print(f"  - {field:20s}: present ({preview})")

        print(f"  - Error samples: {summary['error_samples']}")
        print(f"  - Affected endpoints: {summary['affected_endpoints']}")
        print(f"  - Status breakdown: {summary['status_breakdown']}")
        print(f"  - Signals: {summary['signals']}")

        # Wait another 15s with fault ON to verify window merging and updating
        print("\nWaiting 15s with fault ON to verify window merging and update...")
        time.sleep(15.0)
        incidents_during_fault = query_incidents()
        assert len(incidents_during_fault) == 1, f"Expected exactly 1 incident during fault, found {len(incidents_during_fault)}"
        updated_data = incidents_during_fault[0]
        print(f"Updated Incident: windows={updated_data[6]}, peak_score={updated_data[5]}, errors={updated_data[7]}, severity={updated_data[4]}")
        assert updated_data[6] >= 2, f"Expected >= 2 anomalous windows, got {updated_data[6]}"

        windows_attached = query_incident_windows(inc1_id)
        print(f"Attached incident windows in DB: {len(windows_attached)}")
        assert len(windows_attached) >= 2

        # Step 3: Turn fault OFF and verify resolution after QUIET_WINDOWS=6
        print("\n--- STEP 3: TURNING FAULT OFF & RESOLUTION (QUIET_WINDOWS=6) ---")
        print("Turning fault OFF: POST /_fault/pool_exhaust/off ...")
        demo_post("/_fault/pool_exhaust/off")
        t_off = time.time()

        print("Waiting for 6 consecutive quiet windows (~60-70 seconds) to auto-resolve...")
        resolved = False
        for i in range(12):  # up to 120s
            time.sleep(10.0)
            elapsed = time.time() - t_off
            incidents = query_incidents()
            assert len(incidents) == 1, f"Expected exactly 1 incident during resolution, got {len(incidents)}"
            status = incidents[0][3]
            ended_at = incidents[0][2]
            print(f"  [{int(elapsed):2d}s elapsed] Incident status: {status}, ended_at: {ended_at}")
            if status == "resolved":
                resolved = True
                print(f"  -> Incident #{inc1_id} successfully resolved at {ended_at}!")
                break

        assert resolved, "FAIL: Incident did not resolve after 6 quiet windows!"
        all_incidents = query_incidents()
        assert len(all_incidents) == 1, f"Expected exactly 1 incident produced for fault, got {len(all_incidents)}"
        print(f"-> Verified: pool_exhaust produced exactly ONE incident (#{inc1_id}), successfully resolved.")

        # Step 4: Reopening within Merge Gap Verification
        print("\n--- STEP 4: REOPENING WITHIN MERGE GAP VERIFICATION ---")
        print("Injecting fault within 60s of resolution to test reopening same incident...")
        demo_post("/_fault/pool_exhaust/on")
        t_reopen_start = time.time()

        # Wait until the incident reopens (same ID #1, status='open')
        reopened = False
        for attempt in range(12):  # up to 120s
            time.sleep(10.0)
            elapsed = time.time() - t_reopen_start
            incidents = query_incidents()
            print(f"  [{int(elapsed):2d}s elapsed] Incidents: {len(incidents)}, Status: {incidents[0][3] if incidents else 'none'}")
            if len(incidents) == 1 and incidents[0][3] == "open":
                print(f"  -> Successfully verified REOPENING! Incident #{incidents[0][0]} reopened: status={incidents[0][3]}, windows={incidents[0][6]}")
                reopened = True
                break

        # Turn fault OFF immediately once reopened
        demo_post("/_fault/pool_exhaust/off")
        assert reopened, "FAIL: Incident did not reopen within merge gap!"

        # Wait for it to resolve again
        print("Waiting for reopened incident to resolve after quiet period...")
        for _ in range(12):
            time.sleep(10.0)
            incidents = query_incidents()
            if incidents[0][3] == "resolved":
                print(f"  -> Incident #{inc1_id} resolved again.")
                break
        assert query_incidents()[0][3] == "resolved"

        # Step 5: 5 Minutes of Healthy Traffic -> ZERO New Incidents
        print("\n--- STEP 5: 5 MINUTES (300s) OF HEALTHY TRAFFIC OBSERVATION ---")
        print("Observing 5 full minutes (30 consecutive 10-second windows = 300s) of normal traffic.")
        print("Asserting ZERO new incidents are opened during this healthy period.")

        start_5min = time.time()
        baseline_inc_count = len(query_incidents())
        print(f"Baseline total incidents in DB: {baseline_inc_count}")

        last_print = 0
        while time.time() - start_5min < 300:
            elapsed = int(time.time() - start_5min)
            if elapsed - last_print >= 30:
                last_print = elapsed
                current_incidents = query_incidents()
                open_incidents = [inc for inc in current_incidents if inc[3] == "open"]
                print(f"  [{elapsed:3d}/300s] Healthy traffic running. Total incidents: {len(current_incidents)} (expected {baseline_inc_count}), Open: {len(open_incidents)}")
                assert len(current_incidents) == baseline_inc_count, f"New incident was created during healthy traffic! Count={len(current_incidents)}"
                assert len(open_incidents) == 0, f"An incident was opened during healthy traffic!"
            time.sleep(5.0)

        final_incidents = query_incidents()
        open_incidents = [inc for inc in final_incidents if inc[3] == "open"]
        print(f"\n5-minute healthy observation completed successfully!")
        print(f"Final incident count in DB: {len(final_incidents)} (Baseline: {baseline_inc_count})")
        print(f"New incidents opened during 5 minutes of healthy traffic: 0")
        print(f"Open incidents currently: {len(open_incidents)}")
        assert len(final_incidents) == baseline_inc_count
        assert len(open_incidents) == 0

        print("\n" + "=" * 80)
        print("ALL PHASE 5 VERIFICATION CHECKS PASSED SUCCESSFULLY!")
        print("=" * 80)

    finally:
        stop_all_faults()


if __name__ == "__main__":
    main()
