import json
import time
import urllib.request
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


def query_recent_scores(limit=10):
    conn = psycopg.connect(DB_URL)
    with conn.cursor() as cur:
        cur.execute("""
            SELECT ts, score, hst_score, rule_score, threshold, is_anomaly, warmup, log_count, error_count, new_templates
            FROM window_scores
            ORDER BY ts DESC
            LIMIT %s;
        """, (limit,))
        rows = cur.fetchall()
    conn.close()
    return rows


def main():
    print("=" * 75)
    print("PHASE 4 VERIFICATION: WINDOWER, DETECTOR, SCORES & WARM-UP")
    print("=" * 75)

    # Ensure all faults are off initially
    for f_name in ["cpu", "memleak", "pool_exhaust", "bad_deploy", "slow_db", "tcp_leak"]:
        try:
            demo_post(f"/_fault/{f_name}/off")
        except Exception:
            pass

    # 1. Reset detector using default configuration (WARMUP_WINDOWS=24, MIN_THRESHOLD=0.65)
    print("\n1. CONFIGURING DETECTOR & WARM-UP (DEFAULT 24 WINDOWS):")
    settings = api_get("/api/settings")
    print(f"   Initial Settings: {settings}")
    api_post("/api/settings", {"warmup_windows": 24, "min_threshold": 0.65})
    reset_res = api_post("/api/detector/reset")
    print(f"   Reset response: {reset_res}")

    h = api_get("/api/health")
    det = h["detector"]
    print(f"   Initial State: {det['state']}, Warmup Progress: {det['warmup_progress']} (scored: {det['windows_scored']}/24)")
    assert det["state"] == "warming_up"
    assert det["windows_scored"] == 0

    # 2. Observe warm-up progress over 24 windows (~240s = 4 min)
    print("\n2. OBSERVING DEFAULT WARM-UP WINDOWS (waiting for 24 windows -> 'ready'):")
    last_scored = -1
    while True:
        h = api_get("/api/health")
        det = h["detector"]
        cur_scored = det["windows_scored"]
        if cur_scored != last_scored:
            last_scored = cur_scored
            print(f"   [Warm-up] Windows scored: {cur_scored:2d}/24 | Progress: {int(det['warmup_progress']*100):3d}% | State: {det['state']}")
        
        if det["state"] == "ready" and cur_scored >= 24:
            print(f"   -> Detector transitioned to 'ready'! Warmup complete ({cur_scored}/24 windows learned without alerts).")
            break
        time.sleep(2.0)

    # Verify all warm-up windows had no anomalies
    warmup_records = query_recent_scores(limit=24)
    print(f"\n   Verifying {len(warmup_records)} warm-up window records in DB:")
    for rec in warmup_records:
        assert rec[5] is False, f"Anomaly flagged during warm-up! {rec}"
        assert rec[6] is True, f"Warmup flag was not True during warm-up! {rec}"
    print("   -> Verified: 0 anomalies during entire 24-window warm-up.")

    # 3. Healthy window evaluation
    print("\n3. EVALUATING HEALTHY POST-WARMUP TRAFFIC:")
    time.sleep(12.0)
    scores = query_recent_scores(limit=1)
    if scores:
        s = scores[0]
        print(f"   Healthy Window @ {s[0]}: score={s[1]}, threshold={s[4]}, is_anomaly={s[5]}, warmup={s[6]}")
        assert s[5] is False, "Healthy traffic flagged as anomaly!"
        assert s[1] < s[4], "Healthy score exceeded threshold!"

    # 4. Inject real fault: pool_exhaust
    print("\n4. INJECTING REAL FAULT (POST /_fault/pool_exhaust/on)...")
    res_fault = demo_post("/_fault/pool_exhaust/on")
    print(f"   Fault injected: {res_fault}")

    print("   Waiting for fault window to close and be scored (~15-20s)...")
    anomaly_detected = False
    for attempt in range(8):
        time.sleep(5.0)
        scores = query_recent_scores(limit=3)
        for s in scores:
            if s[5] is True:  # is_anomaly == True
                print(f"   -> REAL INJECTED FAULT DETECTED AS ANOMALY!")
                print(f"      Window: {s[0]}")
                print(f"      Score: {s[1]} (HST={s[2]}, Rule={s[3]})")
                print(f"      Threshold: {s[4]}")
                print(f"      is_anomaly: {s[5]}")
                print(f"      Log count: {s[7]}, Error count: {s[8]}")
                assert s[1] >= s[4], "Anomaly score must be >= threshold"
                anomaly_detected = True
                break
        if anomaly_detected:
            break

    assert anomaly_detected, "Fault was not detected as anomaly!"

    # 5. Turn fault OFF and verify recovery
    print("\n5. TURNING FAULT OFF (POST /_fault/pool_exhaust/off)...")
    demo_post("/_fault/pool_exhaust/off")
    print("   Waiting for recovery window to close (~20s)...")
    time.sleep(22.0)

    recent = query_recent_scores(limit=2)
    latest = recent[0]
    print(f"   Post-recovery Window @ {latest[0]}: score={latest[1]}, is_anomaly={latest[5]}, errors={latest[8]}")
    assert latest[5] is False, "Recovery window should not be anomalous"
    print("   -> Performance recovered, anomaly cleared.")

    # 6. Display recent window_scores table from PostgreSQL
    print("\n" + "=" * 75)
    print("RECENT DATABASE RECORDS FROM window_scores:")
    print("=" * 75)
    all_scores = query_recent_scores(limit=8)
    print(f"{'Timestamp':<26} | {'Score':<7} | {'Rule':<7} | {'HST':<7} | {'Thresh':<7} | {'Anomaly':<8} | {'Warmup':<7} | {'Logs':<5} | {'Errs':<5}")
    print("-" * 95)
    for r in all_scores:
        ts_str = str(r[0])[:25]
        print(f"{ts_str:<26} | {r[1]:<7.4f} | {r[3]:<7.4f} | {r[2]:<7.4f} | {r[4]:<7.4f} | {str(r[5]):<8} | {str(r[6]):<7} | {r[7]:<5} | {r[8]:<5}")

    print("=" * 75)
    print("PHASE 4 VERIFICATION COMPLETE AND PASSED")
    print("=" * 75)


if __name__ == "__main__":
    main()
