#!/usr/bin/env python3
import asyncio
import json
import os
import sys
import threading
import time
import urllib.request
import psycopg
import websockets

COPILOT_URL = "http://localhost:8000"
DEMO_APP_URL = "http://localhost:8001"
WS_URL = "ws://localhost:8000/ws"
DB_URL = os.environ.get("DATABASE_URL", "postgresql://copilot:copilot@localhost:5433/copilot")

# Global list of received WebSocket event envelopes
received_ws_events = []
ws_listener_running = True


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


def demo_get(url_path):
    with urllib.request.urlopen(f"{DEMO_APP_URL}{url_path}", timeout=5) as resp:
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


async def ws_client_loop():
    """Async background task that keeps WebSocket connection alive and records incoming events."""
    global ws_listener_running, received_ws_events
    while ws_listener_running:
        try:
            async with websockets.connect(WS_URL) as ws:
                while ws_listener_running:
                    msg = await ws.recv()
                    event = json.loads(msg)
                    received_ws_events.append(event)
        except Exception:
            if ws_listener_running:
                await asyncio.sleep(1.0)


def start_ws_listener():
    def run():
        asyncio.run(ws_client_loop())
    t = threading.Thread(target=run, daemon=True, name="ws-listener")
    t.start()
    return t


def print_incident_details(inc, label=""):
    print(f"\n{'='*70}")
    print(f"INCIDENT DETAILS {label}:")
    print(f"{'='*70}")
    print(f"  Incident ID       : {inc[0]}")
    print(f"  Started At        : {inc[1]}")
    print(f"  Ended At          : {inc[2]}")
    print(f"  Status            : {inc[3]}")
    print(f"  Severity          : {inc[4]}")
    print(f"  Peak Score        : {inc[5]}")
    print(f"  Anomalous Windows : {inc[6]}")
    print(f"  Error Count       : {inc[7]}")
    print(f"  Title             : '{inc[8]}'")
    print(f"  RCA Status        : {inc[10]}")

    summary = inc[9]
    if isinstance(summary, str):
        summary = json.loads(summary)
    print("\n  Structured Summary JSON:")
    print(f"    - window_start      : {summary.get('window_start')}")
    print(f"    - window_end        : {summary.get('window_end')}")
    print(f"    - top_templates     : {len(summary.get('top_templates', []))} items")
    for t in summary.get('top_templates', [])[:3]:
        print(f"        * {t.get('template')[:50]} | now={t.get('now_per_window')}, ratio={t.get('ratio')}")
    print(f"    - error_samples     : {summary.get('error_samples', [])}")
    print(f"    - affected_endpoints: {summary.get('affected_endpoints', [])}")
    print(f"    - status_breakdown  : {summary.get('status_breakdown', {})}")
    print(f"    - change_events     : {summary.get('change_events', [])}")
    print(f"    - signals           : {summary.get('signals', [])}")


def main():
    global ws_listener_running
    print("=" * 80)
    print("PHASE 5 TARGETED VERIFICATION: FAULTS, SEVERITY, SUMMARIES & WEBSOCKETS")
    print("=" * 80)

    stop_all_faults()

    # Start live WebSocket client listener
    print("\nStarting live WebSocket subscriber to ws://localhost:8000/ws ...")
    start_ws_listener()
    time.sleep(2.0)

    try:
        # Ensure runtime settings: min_threshold=0.50
        api_post("/api/settings", {"min_threshold": 0.50, "warmup_windows": 24})

        # Check detector readiness
        h = api_get("/api/health")
        det = h["detector"]
        print(f"Detector status: state={det['state']}, progress={det['warmup_progress']} (scored: {det['windows_scored']}/24)")

        if det["state"] != "ready":
            print("Waiting for detector default warm-up to reach 'ready' (24 windows)...")
            last_scored = -1
            while True:
                time.sleep(3.0)
                h = api_get("/api/health")
                det = h["detector"]
                cur_scored = det["windows_scored"]
                if cur_scored != last_scored:
                    last_scored = cur_scored
                    print(f"  [Warmup] Windows scored: {cur_scored:2d}/24 | State: {det['state']}")
                if det["state"] == "ready" and cur_scored >= 24:
                    print("  -> Detector is READY!")
                    break

        clear_incidents_db()
        initial_incidents = query_incidents()
        assert len(initial_incidents) == 0, "DB incidents must be empty initially"

        # ----------------------------------------------------------------------
        # TEST 1: bad_deploy
        # ----------------------------------------------------------------------
        print("\n" + "#" * 80)
        print("TEST 1: FAULT INJECTION -> bad_deploy")
        print("#" * 80)
        print("Injecting fault: POST /_fault/bad_deploy/on ...")
        demo_post("/_fault/bad_deploy/on")
        t_inject1 = time.time()

        print("Monitoring windows until incident opens (waiting for 2 anomalous windows)...")
        inc1_opened = None
        for i in range(18):  # up to 90s
            time.sleep(5.0)
            elapsed = time.time() - t_inject1
            incs = query_incidents()
            print(f"  [{int(elapsed):2d}s elapsed] Incidents in DB: {len(incs)}")
            if len(incs) == 1 and incs[0][3] == "open":
                inc1_opened = incs[0]
                print(f"  -> Incident opened! ID: {inc1_opened[0]}, Title: '{inc1_opened[8]}', Severity: {inc1_opened[4]}")
                break

        assert inc1_opened is not None, "FAIL: bad_deploy incident did not open!"
        assert len(query_incidents()) == 1, "FAIL: Exactly one incident must be created for bad_deploy!"
        inc1_id = inc1_opened[0]

        # Verify title mentions POST /checkout
        assert "POST /checkout" in inc1_opened[8] or "checkout" in inc1_opened[8].lower(), f"Title should mention POST /checkout, got '{inc1_opened[8]}'"
        # Verify severity >= medium
        assert inc1_opened[4] in ["medium", "high", "critical"], f"Severity should be >= medium, got {inc1_opened[4]}"

        # Print full details and verify structured summary
        print_incident_details(inc1_opened, label="(bad_deploy Open)")

        summary1 = inc1_opened[9]
        if isinstance(summary1, str):
            summary1 = json.loads(summary1)
        for req_field in ["window_start", "window_end", "top_templates", "error_samples", "affected_endpoints", "status_breakdown", "change_events", "signals"]:
            assert req_field in summary1, f"Summary missing required field: {req_field}"

        # Verify affected_endpoints includes POST /checkout
        checkout_ep = next((ep for ep in summary1.get("affected_endpoints", []) if "checkout" in ep.get("path", "")), None)
        assert checkout_ep is not None, "Affected endpoints must include POST /checkout"
        assert checkout_ep.get("error_rate", 0) > 0, "POST /checkout must show non-zero error rate"

        # Wait 15s with fault ON to verify window merging and updating
        print("\nWaiting 15s with fault ON to observe window merging & updates...")
        time.sleep(15.0)
        inc1_updated = query_incidents()[0]
        print(f"Updated Incident #{inc1_id}: anomalous_windows={inc1_updated[6]}, peak_score={inc1_updated[5]}, errors={inc1_updated[7]}, severity={inc1_updated[4]}")
        assert inc1_updated[6] >= 2, f"Expected >= 2 anomalous windows, got {inc1_updated[6]}"

        # Check attached incident windows in DB
        inc1_windows = query_incident_windows(inc1_id)
        print(f"Attached incident windows in DB for Incident #{inc1_id}: {len(inc1_windows)}")
        for w in inc1_windows:
            print(f"  - Window ts: {w[1]}, Score: {w[2]}")
        assert len(inc1_windows) >= 2, "Incident must have >= 2 attached windows"

        # Turn bad_deploy OFF and verify automatic resolution after 6 quiet windows
        print("\nTurning bad_deploy OFF: POST /_fault/bad_deploy/off ...")
        demo_post("/_fault/bad_deploy/off")
        t_off1 = time.time()

        print("Waiting for 6 consecutive quiet windows (~60-70 seconds) to auto-resolve...")
        inc1_resolved = False
        for i in range(15):  # up to 120s
            time.sleep(8.0)
            elapsed = time.time() - t_off1
            cur_incs = query_incidents()
            assert len(cur_incs) == 1, f"Expected exactly 1 incident during resolution, got {len(cur_incs)}"
            status = cur_incs[0][3]
            ended_at = cur_incs[0][2]
            print(f"  [{int(elapsed):2d}s elapsed] Incident #{inc1_id} status: {status}, ended_at: {ended_at}")
            if status == "resolved" and ended_at is not None:
                inc1_resolved = True
                print(f"  -> Incident #{inc1_id} successfully resolved at {ended_at}!")
                break

        assert inc1_resolved, "FAIL: bad_deploy incident did not resolve after 6 quiet windows!"
        assert len(query_incidents()) == 1, "FAIL: Exactly one incident must remain in DB!"
        print(f"\n-> SUCCESS: bad_deploy produced exactly ONE incident (#{inc1_id}), verified and resolved.")

        # ----------------------------------------------------------------------
        # WAIT PAST MERGE GAP BEFORE TEST 2
        # ----------------------------------------------------------------------
        print("\nWaiting 65 seconds to clear MERGE_GAP_SECONDS=60 from previous incident...")
        time.sleep(65.0)

        # ----------------------------------------------------------------------
        # TEST 2: slow_db
        # ----------------------------------------------------------------------
        print("\n" + "#" * 80)
        print("TEST 2: FAULT INJECTION -> slow_db")
        print("#" * 80)
        print("Injecting fault: POST /_fault/slow_db/on ...")
        demo_post("/_fault/slow_db/on")
        t_inject2 = time.time()

        print("Monitoring windows until incident opens (waiting for 2 anomalous windows)...")
        inc2_opened = None
        for i in range(18):  # up to 90s
            time.sleep(5.0)
            elapsed = time.time() - t_inject2
            incs = query_incidents()
            print(f"  [{int(elapsed):2d}s elapsed] Total Incidents in DB: {len(incs)}")
            if len(incs) == 2 and incs[1][3] == "open":
                inc2_opened = incs[1]
                print(f"  -> Incident #2 opened! ID: {inc2_opened[0]}, Title: '{inc2_opened[8]}', Severity: {inc2_opened[4]}")
                break

        assert inc2_opened is not None, "FAIL: slow_db incident did not open!"
        assert len(query_incidents()) == 2, "FAIL: Exactly one new incident must be created for slow_db (total 2)!"
        inc2_id = inc2_opened[0]
        assert inc2_id != inc1_id, "New fault after merge gap must create a new incident ID"

        # Verify dominant signal is latency-related
        print("\nVerifying dominant signal is latency-related:")
        print(f"  Incident Title: '{inc2_opened[8]}'")
        assert inc2_opened[8] == "Latency anomaly on GET /products", f"Title should be 'Latency anomaly on GET /products', got '{inc2_opened[8]}'"
        print("  -> Confirmed: Title correctly generated as 'Latency anomaly on GET /products'")

        summary2 = inc2_opened[9]
        if isinstance(summary2, str):
            summary2 = json.loads(summary2)

        # Verify affected_endpoints shows GET /products with high p95 latency
        products_ep = next((ep for ep in summary2.get("affected_endpoints", []) if "products" in ep.get("path", "")), None)
        assert products_ep is not None, "Affected endpoints must include GET /products"
        print(f"  GET /products affected metrics: {products_ep}")
        assert products_ep.get("p95_ms", 0) >= 300.0, f"Expected elevated p95 latency for products, got {products_ep.get('p95_ms')}"

        # Print full details and verify structured summary
        print_incident_details(inc2_opened, label="(slow_db Open)")

        for req_field in ["window_start", "window_end", "top_templates", "error_samples", "affected_endpoints", "status_breakdown", "change_events", "signals"]:
            assert req_field in summary2, f"Summary missing required field: {req_field}"

        # Wait 15s with fault ON to observe window merging
        print("\nWaiting 15s with fault ON to observe window merging & updates...")
        time.sleep(15.0)
        inc2_updated = [inc for inc in query_incidents() if inc[0] == inc2_id][0]
        print(f"Updated Incident #{inc2_id}: anomalous_windows={inc2_updated[6]}, peak_score={inc2_updated[5]}, errors={inc2_updated[7]}, severity={inc2_updated[4]}")
        assert inc2_updated[6] >= 2, f"Expected >= 2 anomalous windows, got {inc2_updated[6]}"

        # Check attached incident windows in DB
        inc2_windows = query_incident_windows(inc2_id)
        print(f"Attached incident windows in DB for Incident #{inc2_id}: {len(inc2_windows)}")
        for w in inc2_windows:
            print(f"  - Window ts: {w[1]}, Score: {w[2]}")
        assert len(inc2_windows) >= 2, "Incident must have >= 2 attached windows"

        # Turn slow_db OFF and verify automatic resolution after 6 quiet windows
        print("\nTurning slow_db OFF: POST /_fault/slow_db/off ...")
        demo_post("/_fault/slow_db/off")
        t_off2 = time.time()

        print("Waiting for 6 consecutive quiet windows (~60-70 seconds) to auto-resolve...")
        inc2_resolved = False
        for i in range(15):  # up to 120s
            time.sleep(8.0)
            elapsed = time.time() - t_off2
            cur_incs = query_incidents()
            assert len(cur_incs) == 2, f"Expected exactly 2 incidents in DB, got {len(cur_incs)}"
            inc2_cur = [inc for inc in cur_incs if inc[0] == inc2_id][0]
            status = inc2_cur[3]
            ended_at = inc2_cur[2]
            print(f"  [{int(elapsed):2d}s elapsed] Incident #{inc2_id} status: {status}, ended_at: {ended_at}")
            if status == "resolved" and ended_at is not None:
                inc2_resolved = True
                print(f"  -> Incident #{inc2_id} successfully resolved at {ended_at}!")
                break

        assert inc2_resolved, "FAIL: slow_db incident did not resolve after 6 quiet windows!"
        assert len(query_incidents()) == 2, "FAIL: Exactly 2 incidents must remain in DB!"
        print(f"\n-> SUCCESS: slow_db produced exactly ONE incident (#{inc2_id}), verified and resolved.")

        # ----------------------------------------------------------------------
        # TEST 3: WEBSOCKET EVENT VERIFICATION
        # ----------------------------------------------------------------------
        print("\n" + "#" * 80)
        print("TEST 3: WEBSOCKET EVENT VERIFICATION (ws://localhost:8000/ws)")
        print("#" * 80)
        print(f"Total WebSocket envelopes received by live client: {len(received_ws_events)}")

        events_by_type = {}
        for ev in received_ws_events:
            t = ev.get("type")
            if t not in events_by_type:
                events_by_type[t] = []
            events_by_type[t].append(ev)

        for event_name in ["incident_opened", "incident_updated", "incident_closed"]:
            matching = events_by_type.get(event_name, [])
            print(f"\n  Event Topic '{event_name}': {len(matching)} received")
            assert len(matching) > 0, f"FAIL: Expected WebSocket event '{event_name}' was not received!"
            sample = matching[0]
            print(f"    Sample Envelope:")
            print(f"      type: {sample.get('type')}")
            print(f"      ts  : {sample.get('ts')}")
            data_summary = {k: v for k, v in sample.get('data', {}).items() if k not in ['summary']}
            print(f"      data: {data_summary}")

        print("\n-> SUCCESS: Verified all 3 required WebSocket events (incident_opened, incident_updated, incident_closed) were published and received!")

        # ----------------------------------------------------------------------
        # TEST 4: HEALTH & FAULT CONFIRMATION
        # ----------------------------------------------------------------------
        print("\n" + "#" * 80)
        print("TEST 4: SYSTEM HEALTH & FAULT CONFIRMATION")
        print("#" * 80)

        # Check demo app faults
        faults_data = demo_get("/_fault")
        faults_list = faults_data.get("faults", []) if isinstance(faults_data, dict) else faults_data
        active_faults = [f["name"] for f in faults_list if f.get("active", False)]
        print(f"Active faults in demo_app: {active_faults}")
        assert len(active_faults) == 0, f"All faults must be OFF, found active: {active_faults}"
        print("-> Confirmed: ALL faults are OFF.")

        # Check copilot health
        health = api_get("/api/health")
        print(f"Copilot Health Status: {health}")
        assert health.get("ok") is True, "System health must be ok=True"
        assert health.get("db") is True, "DB health must be True"
        assert health.get("collector", {}).get("running") is True, "Collector must be running"
        assert health.get("detector", {}).get("state") == "ready", "Detector state must be 'ready'"
        print("-> Confirmed: Detector and backend application remain HEALTHY and READY.")

        # Restore default MIN_THRESHOLD=0.65
        print("\nRestoring default MIN_THRESHOLD=0.65 ...")
        api_post("/api/settings", {"min_threshold": 0.65})
        final_settings = api_get("/api/settings")
        print(f"Final Runtime Settings: {final_settings}")
        assert final_settings.get("min_threshold") == 0.65, f"Expected min_threshold=0.65, got {final_settings.get('min_threshold')}"
        print("-> Confirmed: Default MIN_THRESHOLD restored to 0.65.")

        print("\n" + "=" * 80)
        print("ALL TARGETED PHASE 5 VERIFICATION CHECKS PASSED SUCCESSFULLY!")
        print("=" * 80)

    finally:
        ws_listener_running = False
        try:
            api_post("/api/settings", {"min_threshold": 0.65})
        except Exception:
            pass
        stop_all_faults()


if __name__ == "__main__":
    main()
