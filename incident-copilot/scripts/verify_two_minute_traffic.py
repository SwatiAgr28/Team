import json
import time
import urllib.request
import psycopg

DB_URL = "postgresql://copilot:copilot@localhost:5433/copilot"
DEMO_APP_URL = "http://localhost:8001"


def get_active_faults():
    with urllib.request.urlopen(f"{DEMO_APP_URL}/_fault", timeout=5) as resp:
        data = json.loads(resp.read().decode())
        return [f["name"] for f in data.get("faults", []) if f.get("active")]


def query_db_state():
    conn = psycopg.connect(DB_URL)
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM logs;")
        total_logs = cur.fetchone()[0]

        cur.execute("SELECT key, value FROM app_counters;")
        counters = dict(cur.fetchall())

        cur.execute("SELECT template_id, template, count, level_hint FROM templates ORDER BY template_id ASC;")
        templates = cur.fetchall()

    conn.close()
    return total_logs, counters, templates


def main():
    print("=" * 70)
    print("PHASE 3 VERIFICATION: 2-MINUTE HEALTHY TRAFFIC OBSERVATION")
    print("=" * 70)

    # 1. Ensure no faults are active
    active = get_active_faults()
    print(f"Checking demo app faults: {len(active)} active faults -> {active}")
    if active:
        for f_name in active:
            print(f"Turning off fault: {f_name}")
            req = urllib.request.Request(f"{DEMO_APP_URL}/_fault/{f_name}/off", data=b"", method="POST")
            urllib.request.urlopen(req, timeout=5)
        time.sleep(1.0)
        active = get_active_faults()
        assert len(active) == 0, f"Failed to turn off faults: {active}"

    # 2. Beginning snapshot (t = 0)
    t0_logs, t0_counters, t0_templates = query_db_state()
    print("\n--- SNAPSHOT AT START (t = 0s) ---")
    print(f"Total Logs in DB: {t0_logs}")
    print(f"logs_processed Counter: {t0_counters.get('logs_processed', 0)}")
    print(f"Template Count: {len(t0_templates)} (Required: 5-12)")
    for t in t0_templates:
        print(f"  [ID {t[0]}] count={t[2]}, level={t[3]}: {t[1]}")

    # 3. Wait 120 seconds with normal traffic
    print("\nRunning normal load-generator traffic for 120 seconds (2 minutes)...")
    for sec in range(30, 150, 30):
        time.sleep(30)
        logs_now, counters_now, tmpl_now = query_db_state()
        print(f"  [t + {sec}s] Logs: {logs_now} (+{logs_now - t0_logs}), Templates: {len(tmpl_now)}")

    # 4. Final snapshot (t = 120s)
    t120_logs, t120_counters, t120_templates = query_db_state()
    print("\n--- SNAPSHOT AT END (t = 120s) ---")
    print(f"Total Logs in DB: {t120_logs} (Delta: +{t120_logs - t0_logs})")
    print(f"logs_processed Counter: {t120_counters.get('logs_processed', 0)} (Delta: +{t120_counters.get('logs_processed', 0) - t0_counters.get('logs_processed', 0)})")
    print(f"Template Count: {len(t120_templates)} (Required: 5-12, Delta: +{len(t120_templates) - len(t0_templates)})")
    for t in t120_templates:
        # Find matching initial count
        old_count = next((ot[2] for ot in t0_templates if ot[0] == t[0]), 0)
        print(f"  [ID {t[0]}] count={t[2]} (+{t[2] - old_count}), level={t[3]}: {t[1]}")

    # Verification assertions
    assert len(t0_templates) >= 5 and len(t0_templates) <= 12, "Initial template count not in 5-12 range"
    assert len(t120_templates) == len(t0_templates), "Normal traffic created new templates! Template count must be stable"
    assert t120_logs > t0_logs, "No new logs ingested during 2-minute run"
    assert t120_counters.get('logs_processed', 0) > t0_counters.get('logs_processed', 0), "logs_processed counter did not advance"

    print("\n" + "=" * 70)
    print("VERIFICATION SUCCESSFUL: Templates are stable (0 new templates created).")
    print(f"Ingested {t120_logs - t0_logs} new logs into DB during the 2-minute period.")
    print("=" * 70)


if __name__ == "__main__":
    main()
