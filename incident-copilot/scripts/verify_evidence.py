import urllib.request
import json
import time

base = "http://localhost:8001"

def get(path):
    with urllib.request.urlopen(base + path, timeout=10) as resp:
        return json.loads(resp.read().decode())

def post(path):
    req = urllib.request.Request(base + path, data=b"", method="POST")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode())

def measure_latency(samples=5):
    latencies = []
    for _ in range(samples):
        t0 = time.perf_counter()
        with urllib.request.urlopen(base + "/products?user=1", timeout=10) as resp:
            resp.read()
        latencies.append((time.perf_counter() - t0) * 1000)
    return round(sum(latencies) / len(latencies), 2)

print("\n" + "="*70)
print("TEST EVIDENCE 1: MEMORY LEAK FAULT (memleak)")
print("="*70)

# Baseline before activation
m_before = get("/_metrics")
rss_baseline = m_before["rss_mb"]
faults_before = m_before["faults"]
print("1. BEFORE ACTIVATION:")
print(f"   Baseline RSS: {rss_baseline} MB")
print(f"   Active Faults: {faults_before}")

# Activate fault
print("\n2. ACTIVATING FAULT (POST /_fault/memleak/on)...")
res_on = post("/_fault/memleak/on")
print(f"   Response: {res_on}")

print("\n3. DURING FAULT (sampling RSS every second for 6 seconds):")
for i in range(1, 7):
    time.sleep(1.0)
    m = get("/_metrics")
    rss_val = m["rss_mb"]
    faults_val = m["faults"]
    delta = round(rss_val - rss_baseline, 2)
    print(f"   [t + {i}s] RSS: {rss_val} MB (delta: +{delta} MB, active faults: {faults_val})")

# Turn fault OFF
print("\n4. IMMEDIATELY AFTER TURNING OFF (POST /_fault/memleak/off):")
res_off = post("/_fault/memleak/off")
m_immediate = get("/_metrics")
immediate_rss = m_immediate["rss_mb"]
print(f"   Response: {res_off}")
print(f"   Immediate RSS: {immediate_rss} MB")

# After a few seconds
print("\n5. AFTER A FEW SECONDS (repeated readings):")
for i in range(1, 6):
    time.sleep(1.0)
    m = get("/_metrics")
    rss_val = m["rss_mb"]
    faults_val = m["faults"]
    delta_base = round(rss_val - rss_baseline, 2)
    print(f"   [t + {i}s after OFF] RSS: {rss_val} MB (delta from baseline: {delta_base:+} MB, active faults: {faults_val})")

print("\n" + "="*70)
print("TEST EVIDENCE 2: CPU SATURATION FAULT (cpu)")
print("="*70)

# Before fault
m_cpu_before = get("/_metrics")
lat_before = measure_latency()
threads_before = m_cpu_before["threads"]
cpu_before = m_cpu_before["cpu_pct"]
faults_cpu_before = m_cpu_before["faults"]
print("1. BEFORE ACTIVATION:")
print(f"   CPU Usage: {cpu_before}%")
print(f"   Threads: {threads_before}")
print(f"   GET /products Latency: {lat_before} ms")
print(f"   Active Faults: {faults_cpu_before}")

# Activate CPU fault
print("\n2. ACTIVATING CPU FAULT (POST /_fault/cpu/on)...")
res_cpu_on = post("/_fault/cpu/on")
print(f"   Response: {res_cpu_on}")

print("\n3. DURING FAULT (2 busy-loop workers active, 4 samples):")
for i in range(1, 5):
    time.sleep(1.2)
    m = get("/_metrics")
    lat = measure_latency()
    cpu_val = m["cpu_pct"]
    thr_val = m["threads"]
    thr_delta = thr_val - threads_before
    print(f"   [Sample {i}] CPU: {cpu_val}%, Threads: {thr_val} (baseline+{thr_delta}), GET /products Latency: {lat} ms")

# Turn OFF CPU fault
print("\n4. TURNING CPU FAULT OFF (POST /_fault/cpu/off)...")
res_cpu_off = post("/_fault/cpu/off")
print(f"   Response: {res_cpu_off}")

print("\n5. AFTER TURNING OFF (performance recovery):")
for i in range(1, 6):
    time.sleep(1.0)
    m = get("/_metrics")
    lat = measure_latency()
    cpu_val = m["cpu_pct"]
    thr_val = m["threads"]
    faults_val = m["faults"]
    print(f"   [t + {i}s after OFF] CPU: {cpu_val}%, Threads: {thr_val}, GET /products Latency: {lat} ms (active faults: {faults_val})")

print("\n" + "="*70)
