# Pre-Populated System Assumptions — Incident Copilot

This document records architectural, operational, and development assumptions for Incident Copilot.
All assumptions adhere to `INCIDENT_COPILOT_MASTER_PROMPT.md`.

## Core System Assumptions

1. **Host Database Port Mapping (5433):**
   PostgreSQL inside Docker runs on standard internal port `5432`, but is exposed on host port `5433` (via `${DB_HOST_PORT:-5433}`) to prevent port collisions with any local PostgreSQL instance installed on the host machine. Internal Docker network communication uses `db:5432`.

2. **Internal TCP Sink Server in Demo App:**
   The `tcp_leak` fault simulator runs an in-process TCP sink server on `127.0.0.1:9099` inside the `demo_app` container. Both client sockets and sink sockets reside inside the same container, causing socket counts to be directly measurable via Linux `/proc/net/tcp` without requiring an additional Docker service.

3. **Products Table Idempotency:**
   The `products` table schema is defined in `copilot/app/schema.sql` for initial database provisioning. In addition, `demo_app` verifies `CREATE TABLE IF NOT EXISTS products(...)` on startup and seeds 50 sample product rows only if the table is empty, ensuring idempotency across restarts.

4. **Resource Constraints and Memory Cap:**
   The `memleak` fault is strictly capped in code at 500 MB (100 allocations of 5 MB). The `demo_app` container is configured with Docker `mem_limit: 1g` as a safety boundary to protect the host operating system from memory exhaustion. All memory allocations are freed, `gc.collect()` is invoked, and glibc arenas are released back to the OS via `ctypes.CDLL("libc.so.6").malloc_trim(0)` upon turning the fault off, ensuring immediate RSS return to baseline.

5. **Evaluation Modes & Durations:**
   The evaluation harness supports three execution modes:
   - `quick` (default): 6 faults × 1 run, 1-minute observation (~25 min), suitable for development.
   - `standard`: 6 faults × 2 runs, 3-minute observation (~50 min), suitable for team review.
   - `full`: 6 faults × 3 runs, 5-minute observation (~75 min), suitable for final report numbers.

6. **Offline Operation & LLM Modes:**
   The system operates fully offline without an Anthropic API key by defaulting to `LLM_MODE=mock` (deterministic rule-based analysis) or `LLM_MODE=cached` (fixture-based responses while still executing live evidence tools). Live mode (`LLM_MODE=live`) requires `ANTHROPIC_API_KEY` and degrades gracefully to `mock` if the key is missing or invalid.

7. **Dual Anomaly Detection (HST + Rule Score):**
   To ensure high demo reliability and prevent misses on deterministic edge-case failures (such as complete volume drops or immediate 5xx spikes), the final window anomaly score is calculated as `score = max(hst_score, rule_score)`. The detector uses adaptive thresholding (`max(0.65, mean + 3*std)`) with anti-poisoning (learning only on non-anomalous windows after warm-up).

## Phase 1 Infrastructure Assumptions

8. **Repository Working Directory:**
   The repository root is `incident-copilot/` located within `/Users/swatiagrawal/Desktop/TEAM/incident-copilot`.

9. **Database Initialization:**
   Database schema `copilot/app/schema.sql` is mounted to `/docker-entrypoint-initdb.d/schema.sql` inside the `postgres:16` container. PostgreSQL executes this script on first volume creation to establish all 14 tables and initial counter rows.

## Phase 2 Demo App & Fault Injection Assumptions

10. **CPU Saturation Implementation & Real-Time Sampling:**
    The CPU fault uses exactly 2 busy-loop worker threads running while active, as specified in Section 7.4. Process CPU utilization is continuously sampled every 1.0s by a background daemon thread in `metrics.py` via `psutil.Process().cpu_percent(None)` so that `/_metrics` reports real-time 1s window CPU utilization (~100%) rather than an average diluted across previous idle periods. Endpoint latency increases measurably during the fault due to CPU saturation and recovers upon fault deactivation.

11. **TCP Sink Server Socket Counting:**
    The in-process TCP sink server (`127.0.0.1:9099`) accepts connections and holds them open. Connecting 300 client sockets internally creates 300 client-side and 300 server-side socket endpoints inside the container network namespace, resulting in ~600 ESTABLISHED sockets in `/proc/net/tcp`.

12. **Connection Pool Exhaustion:**
    `pool_exhaust` borrows all available connections from the psycopg pool and retains them until toggled off. Subsequent requests to `/products` and `/checkout` time out against the connection pool after a 0.8s timeout, raising `PoolTimeout`, emitting `ERROR shop db error: PoolTimeout`, and returning HTTP 503 Service Unavailable.

## Phase 3 Ingestion, Parser & Clustering Assumptions

13. **File Tailing & Resumption:**
    `LOG_FILE` (`/logs/app.log`) and `CHANGES_FILE` (`/logs/changes.log`) are continuously tailed with inode tracking to support log rotation and size checks to handle file truncation. By default (`INGEST_FROM_START=false`), tailing begins from the end of each file on initial start, reading only complete newline-terminated lines and polling every 0.5 seconds.

14. **Drain3 Template Clustering & Masking:**
    Drain3 operates with parameters `drain_sim_th=0.5`, `drain_depth=4`, `max_clusters=1000`, and blank prefix/suffix alongside 6 regex masking instructions (`user=\d+`, `order_id=\d+`, `\b\d+ms\b`, `\bcount=\d+`, `entries=\d+`, `\b\d+\b`). This ensures that variable user IDs and latency figures collapse into unified templates, keeping the template count stable (2 templates during healthy traffic, 5–12 across faults). State persistence is maintained via `/data/drain3_state.bin`.

15. **Template Level Hint Escalation:**
    A template's `level_hint` records the highest severity level observed for that cluster (`DEBUG` < `INFO` < `WARNING` < `ERROR` < `CRITICAL`). When an HTTP template (such as `POST /checkout`) is observed with 500 status under fault conditions, its level hint automatically escalates to `ERROR` in the `templates` database table.

## Phase 4 Windower, Detector, Scores & Warm-Up Assumptions

16. **Fixed-Window Wall-Clock Alignment & Outage Handling:**
    Windows are 10-second wall-clock aligned intervals (`(epoch // 10) * 10`). Logs are strictly assigned to windows using their own parsed timestamps. A 2.0-second grace period (`now > window_end + 2.0s`) ensures in-flight log lines are collected before window closure. Time gaps without incoming logs emit explicit empty windows (`volume=0`), enabling the rule-based component to detect complete service outages (`volume == 0 and prior_volume > 0.05`).

17. **39-Feature Vector Representation:**
    Every window generates a 39-feature vector bounded strictly to `[0, 1]` for River Half-Space Trees: 32 template hash buckets (`template_id % 32`), `volume` (capped at 200), `error_rate`, `warn_rate`, `http_5xx_rate`, `latency_p95` (using linear interpolation on observed request latencies, scaled against 5000ms), `new_templates` (scaled against 5), and `distinct_templates` (scaled against 20).

18. **River Half-Space Trees Initialization & Warm-Up:**
    The detector implements River `HalfSpaceTrees(n_trees=25, height=15, window_size=250, seed=42)`. During warm-up (`warmup_windows=24`, ~4 minutes), incoming windows strictly call `learn_one` once per window, persisting scores with `warmup=True` and `is_anomaly=False`. Combining HST scores with deterministic rule scores (`score = max(hst_score, rule_score)`) ensures immediate, reliable fault detection (5xx spikes, connection exhaustion, latency surges, outages) while River's Half-Space Trees accumulates its streaming window.

19. **Adaptive Thresholding & Anti-Poisoning:**
    Threshold follows the exact specified formula `threshold = max(MIN_THRESHOLD, mean + 3*std)` of the last 120 non-anomalous scores (`MIN_THRESHOLD=0.65`). Anti-poisoning ensures that whenever a window is flagged as an anomaly (`score >= threshold`), it is strictly excluded from `model.learn_one` and excluded from `non_anomalous_scores` history, preserving a clean baseline.

20. **Online Welford Baseline Tracking:**
    Per-template running mean and $M_2$ variance are continuously updated across non-anomalous windows using Welford's algorithm and upserted into `template_baselines`.

## Phase 5 Incident Manager, Severity & Summaries Assumptions

21. **Two-Window Incident Trigger Threshold:**
    To eliminate transient single-window alerts and false alarms, an incident only opens after `OPEN_MIN_ANOMALOUS=2` anomalous windows occur within `MERGE_GAP_SECONDS=60`. Transient isolated anomalies that do not recur within 60s are purged without creating an incident in the database.

22. **Merge Gap & Window Attachment:**
    Subsequent anomalous windows occurring within `MERGE_GAP_SECONDS=60` of the active incident's last anomalous window are merged into the existing incident and recorded in `incident_windows`. The active incident's `peak_score`, `anomalous_windows`, `error_count`, severity, and summary JSON are updated in-place and published via `incident_updated`.

23. **Monotonic Severity Calculation:**
    Severity is computed strictly via the Section 8.5 additive point formula:
    `points = (2 if peak_score >= 0.8 else 1) + (1 if anomalous_windows >= 3 else 0) + (1 if anomalous_windows >= 9 else 0) + (1 if error_count >= 20 else 0) + (1 if max_http_5xx_rate >= 0.3 else 0)`.
    Mapping: $\le 1$ = `low`, $2$ = `medium`, $3$ = `high`, $\ge 4$ = `critical`.
    Monotonicity is enforced so that while an incident remains open, severity never decreases, even if later windows within the incident have lower scores.

24. **Resolution and Reopening Semantics:**
    An active incident automatically transitions to `status='resolved'` with `ended_at` recorded once `QUIET_WINDOWS=6` consecutive non-anomalous windows occur. If a new anomalous window arrives within `MERGE_GAP_SECONDS=60` following resolution, the incident is reopened (`status='open'`, `ended_at=None`) to preserve incident continuity during intermittent flapping, rather than creating a fragmented new incident record.

25. **Dominant Signal Title Generation & Structured Summaries:**
    Incident titles are generated dynamically by inspecting dominant operational signals: endpoint error spikes (e.g. `Error spike on POST /checkout`), endpoint latency anomalies (e.g. `Latency anomaly on GET /products`), complete volume dropouts (`Log volume drop`), or novel template clusters (`New error pattern detected`). Incident summaries persist rich structured JSON containing `window_start`, `window_end`, `top_templates` with baseline count comparison ratios, up to 3 distinct `error_samples`, `affected_endpoints` metrics, `status_breakdown`, `change_events` (within $-10$ min of start to end), and active `signals`.

## Phase 6 Metrics Sampler, DB Stats, TCP Stats & Changes Ingestion Assumptions

26. **Periodic 5-Second Metrics Sampling:**
    `MetricsSampler` executes in a background thread every 5.0 seconds. It pulls `DEMO_APP_URL/_metrics` (`source='demo_app'`), collects Copilot host process & system metrics via psutil (`source='copilot_host'`), and collects PostgreSQL connection/query stats via `pg_stat_activity` (`db_samples`).

27. **Demo App Unavailability Tolerance:**
    If `demo_app` is unreachable or returns an HTTP error, the sampler gracefully stores a sample with null metrics and `extra={"error": str(e)}` rather than throwing an unhandled exception or stopping the sampler. Copilot host and database metrics sampling continue unhindered.

28. **11-State TCP Socket Tracking & procfs Parsing:**
    TCP socket counts are collected by parsing Linux `/proc/net/tcp` and `/proc/net/tcp6`, mapping all hex states to the 11 standard state names (`ESTABLISHED`, `SYN_SENT`, `SYN_RECV`, `FIN_WAIT1`, `FIN_WAIT2`, `TIME_WAIT`, `CLOSE`, `CLOSE_WAIT`, `LAST_ACK`, `LISTEN`, `CLOSING`). On non-Linux development or fallback environments where `/proc/net/tcp` is unavailable, `ss -tan` is used.

29. **PostgreSQL Activity & Longest Query Aggregation:**
    PostgreSQL stats are aggregated atomically via `pg_stat_activity` filtering on `datname = current_database() AND pid != pg_backend_pid()`. Active, idle, idle in transaction, and lock wait counts are recorded alongside the longest active query duration (`longest_query_s`). Up to 5 sample queries are selected and truncated to 200 characters.

30. **Changes Log Tail & Duplicate Prevention:**
    Changes from `CHANGES_FILE` (`/logs/changes.log`) are tailed and ingested into the `changes` table with deduplication (`SELECT 1 FROM changes WHERE ts = %s AND text = %s LIMIT 1;`). Newly ingested changes trigger a `change` event publication on the event bus, which broadcasts across active WebSockets.

31. **WebSocket Metrics Event Broadcast:**
    Each 5-second sampling cycle broadcasts a `metrics` event containing serialized `demo_app`, `copilot_host`, and `db` samples to connected WebSocket clients via `/ws`, and exposes `/metrics/latest` for instantaneous API polling.

## Phase 7 Evidence Tools, RCA Agent & Savings Counters Assumptions

32. **Evidence Tools Truncation & Schema Validation:**
    Evidence investigation tools enforce a strict 2048-byte output truncation limit to protect the context window of LLM iterations. Outputs serialize to JSON before truncation with an explicit `... [truncated]` suffix.

33. **Confidence Scoring & Source Capping:**
    RCA confidence score follows `0.55 + 0.10 * min(4, distinct_sources)`, capped at 0.95. A safety cap of 0.60 is enforced whenever fewer than two distinct evidence sources are cited, and a cap of 0.50 is enforced for `unknown` classifications.

34. **Deterministic Mock Analysis Order:**
    Mock analyzer evaluates real measured evidence against the 6 fault signatures in order (`pool_exhaust`, `bad_deploy`, `cpu`, `memleak`, `slow_db`, `tcp_leak`) based on specific telemetry thresholds (error path concentration, pool saturation, CPU surge, RSS growth, query latency, TCP socket inflation).

35. **Cached Mode Tool Execution:**
    Cached mode executes the actual evidence investigation tools against the real database and streams live `rca_step` events before mapping the diagnosed category to the corresponding static fixture file, ensuring the frontend experience and WebSocket step timeline remain indistinguishable from live analysis.

36. **Automatic Escalation Re-Run & Cooldown:**
    Automatic RCA runs require at least 3 anomalous windows and severity at or above `RCA_MIN_SEVERITY` (default `medium`). Re-runs only trigger if the incident's severity escalates by at least one level following a completed RCA run, capped at 2 automatic runs total. A global 60-second cooldown is enforced between LLM calls, but manual API triggers (`POST /api/incidents/{id}/analyze`) are always permitted.

37. **Naive Baseline Cost Assumptions:**
    Naive LLM cost calculations in `/api/savings` assume a per-log processing architecture where each log requires 150 input tokens and 100 output tokens, priced at configured model rates ($0.000003/input token and $0.000015/output token).

## Phase 8 REST API & WebSocket Assumptions

38. **Standard Error Envelope Format:**
    All 4xx and 5xx HTTP responses strictly conform to the format `{"error": {"code": "...", "message": "..."}}`. Custom FastAPI exception handlers format `HTTPException`, `RequestValidationError`, and unexpected exceptions uniformly across all endpoints.

39. **Bounded WebSocket Client Queue & Backpressure:**
    Each active client connection on `/ws` is allocated a dedicated bounded `asyncio.Queue` (capacity 100). When a slow client causes the queue to saturate (`QueueFull`), the oldest event is silently dropped to avoid backpressure stalling or memory leakage. Disconnected sockets are caught and purged immediately.

40. **Server Heartbeat Ping:**
    A background heartbeat coroutine transmits a `{"type": "ping", "ts": "...", "data": {}}` envelope every 15 seconds across active WebSockets. If a client transmits `ping`, the server responds with a `pong` envelope.

41. **Fault Proxy Logging:**
    Calls to `POST /api/faults/{name}/{state}` emit a structured `fault_events: fault=... action=... duration=...` log entry in the Copilot log stream to facilitate automated verification by benchmark harnesses independently of the application's `changes.log`.

42. **Background Evaluation Benchmark:**
    `POST /api/evaluation/run` dispatches an asynchronous background worker thread to execute the benchmark suite without blocking the REST API event loop. Concurrent evaluations are rejected with HTTP 409 Conflict. Results persist directly to the `eval_runs` database table.

## Phase 9 Frontend Dashboard Assumptions

43. **Self-Contained Local Typography:**
    All font assets (Inter and JetBrains Mono) are imported locally via `@fontsource/inter` and `@fontsource/jetbrains-mono` npm packages and bundled directly into static assets via Vite, ensuring zero dependencies on external font CDNs or internet connectivity during offline operation.

44. **Client-Side Live Buffers and Reducer Architecture:**
    WebSocket events stream into a client-side singleton store managed by a centralized reducer (`useLiveStore`). A rolling 30-minute buffer (`THIRTY_MINUTES_MS = 1800000`) is maintained in-memory for anomaly scores, log volume by level, and multi-source system telemetry (CPU, memory, latency, DB connections), ensuring charts update smoothly without database re-fetching on every window tick.

45. **Relative and Browser-Local Time Representation:**
    All timestamps received in UTC ISO-8601 strings are rendered in the user's browser local time with UTC timestamps preserved in hover tooltips. Relative time indicators (e.g., "12s ago", "3m ago") re-render each second to maintain live accuracy.

46. **Reverse Proxy API Base Routing:**
    Frontend nginx configuration proxies `/api/` to `http://copilot:8000/api/` and `/ws` with HTTP 1.1 upgrade headers to `http://copilot:8000/ws`. The frontend API client uses relative base paths (`/api`, `/ws`), ensuring complete independence from host port remapping and zero CORS configuration overhead.

47. **Error Boundary & Graceful Degradation:**
    All page routes are wrapped in a top-level React Error Boundary. If an unhandled client runtime exception occurs, an informative card with the error message and a reload option is presented rather than crashing the browser tab.

## Phase 10 Evaluation Harness & Seed Script Assumptions

48. **Universal Harness Execution Environment:**
    The evaluation harness (`scripts/evaluate.py` + `app.eval.harness`) is built using standard Python libraries (`urllib.request`, `json`, `statistics`, `dataclasses`, `argparse`) so that it executes identically on the host OS against `localhost:8000` / `localhost:5433` and inside the Docker container against `db:5432` / `localhost:8000`. Both CLI and the `/api/evaluation/*` backend endpoints invoke the exact same core engine.

49. **Idempotent Seed Script Strategy:**
    `scripts/seed_demo.py` pre-fills 15 minutes of realistic baseline history using keyed `INSERT ... ON CONFLICT DO NOTHING` on `products`, `templates`, `template_baselines`, and `window_scores`, and timestamp range verification on `metrics_samples` and `db_samples`. Multiple successive executions insert zero duplicate records and preserve all existing user incidents and live tracking data.

50. **Ground Truth Validation and Keyword Matching:**
    Ground truth categories are strictly mapped per Section 13: `cpu` -> `cpu_saturation`, `memleak` -> `memory_leak`, `pool_exhaust` -> `db_connection_pool_exhaustion`, `bad_deploy` -> `bad_deployment`, `slow_db` -> `slow_database`, `tcp_leak` -> `network_tcp_leak`. Keyword hits are verified by case-insensitive substring searching across the RCA `root_cause`, `summary`, and `evidence` text against canonical symptom vocabularies.

51. **Guaranteed Fault Deactivation in Harness:**
    Fault deactivation is wrapped in a mandatory `try ... finally` block within `execute_fault_run`. Regardless of whether detection times out, RCA errors out, or an exception is thrown, `POST /api/faults/{name}/off` is executed and verified via `/api/faults`, guaranteeing that all faults remain OFF at the conclusion of every test cycle.

52. **Static Baseline Comparison Rule:**
    The static alerting baseline rule evaluates whether 3 consecutive 10-second tumbling windows (30 seconds total) recorded an `http_5xx_rate > 0.10` (10%). This rule fires on `bad_deploy` and `pool_exhaust` (delay ~30s), but misses `cpu`, `memleak`, `slow_db`, and `tcp_leak`, empirically validating the multi-modal anomaly detection advantage of Incident Copilot.

53. **Healthy Score Ceiling for Threshold Stability:**
    To prevent transitional or low-grade elevated scores during fault recovery or ramp-up from poisoning the running Welford/adaptive threshold history, non-anomalous score updates (`non_anomalous_scores`) enforce a healthy score ceiling (`combined_score <= 0.25`). This preserves a pure healthy baseline distribution (`mean ~0.03, std ~0.02`), keeping the adaptive threshold rock-solid at `MIN_THRESHOLD=0.65` across multiple consecutive fault injection runs.

54. **Deterministic RCA Fault Disambiguation:**
    Deterministic RCA classification prioritizes direct database-level query measurements (`longest_query_max >= 1.0` or `pg_sleep`) for `slow_database` before evaluating pool connection timeouts, disambiguating database maintenance latency from connection-holding pool exhaustion. Endpoints evidence checks verify error concentration (`POST /checkout` vs `GET /products`) to reliably distinguish single-path regression (`bad_deployment`) from systemic failures.

55. **Incremental Checkpointing & System Sleep Assertion:**
    The evaluation harness writes an intermediate progress report (`_save_checkpoint`) to `results/eval_checkpoint.json` and `results/eval_checkpoint.md` after every completed fault run and upon interruption, ensuring partial progress is preserved if execution is stopped. On macOS host systems, full benchmark suites are asserted against system idle sleep, display sleep, and App Nap via `caffeinate -dimsu` to guarantee precise wall-clock recovery timers.





