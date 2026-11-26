# MASTER BUILD PROMPT — INCIDENT COPILOT

> **v2.** Save this file in the repo root as `INCIDENT_COPILOT_MASTER_PROMPT.md`. It is the single source of truth. Do NOT paste it in and ask for everything at once: execute **one phase at a time** using the kickoff prompts in Section 21, verifying each phase before the next. Do not ask questions mid-phase. Where something is ambiguous, pick the most reasonable option, record it in `docs/ASSUMPTIONS.md`, and continue.

---

## 0. HOW YOU (THE BUILDING AGENT) MUST WORK

1. The project to build is: backend, detection pipeline, AI agent, demo app, fault injector, load generator, database, frontend dashboard, tests, evaluation harness, Docker setup, and documentation. **Phase-gated execution:** when given a phase number (Section 21), build ONLY that phase, verify it, report, and STOP. Never start a later phase on your own, and do not rewrite earlier-phase files unless a check fails. If no phase is named, build all phases in order, stopping to fix any failing check.
2. No placeholders, no `TODO`, no "left as an exercise", no stub functions, no fake hard-coded data in the UI. Everything shown in the dashboard must come from the real pipeline.
3. Work in the phases in Section 17. After each phase run that phase's checks (Section 17 'Check' lines and Section 16). Fix failures before reporting. A phase report must contain real command output, the list of files created/changed, and anything that could not be verified.
4. Everything must start with one command: `docker compose up --build` (or `make up`). Nothing may require manual database setup, manual migrations or manual file edits, except putting an optional API key in `.env`.
5. The whole system must work **fully offline** (no LLM API key) using `LLM_MODE=mock` or `LLM_MODE=cached`, and use the real LLM when `LLM_MODE=live` and a key is present.
6. Write clean, typed, commented, production-style code. Python 3.12 with type hints, TypeScript strict mode, no dead code.
7. At the end, produce `docs/BUILD_REPORT.md`: what was built, what was verified (with command outputs), known limitations, and the exact demo steps.

---

## 1. PROJECT IDENTITY

- **Name:** Incident Copilot
- **Tagline:** AI-Assisted Automated Incident Detection and Root Cause Analysis
- **Context:** B.Tech CSE Semester VII project (course 9CS 23.372), Mody University of Science and Technology. Team: Rea Soni, Swati Kumari Agrawal, Anushka Kataria. Mentor: Dr. Somil Jain. Put these in the README and the dashboard "About" footer.
- **One-paragraph description:** Incident Copilot collects logs from HTTP services, system logs and application files, converts raw log lines into structured templates using Drain3, and continuously monitors template patterns with an online anomaly detector (River Half-Space Trees). Related anomalies are grouped into incidents and stored in PostgreSQL. Only when a significant incident is detected does an AI agent investigate it, using application logs, CPU and memory usage, network (TCP) statistics, database activity and recent changes, to produce a probable root cause, a confidence score, supporting evidence and remediation steps.
- **Core thesis to prove with numbers:** *Detect cheaply and continuously; call the expensive LLM only when a real incident needs explaining.* The dashboard and evaluation must show "N log lines processed → M LLM calls" and the savings versus a naive per-log LLM approach.

### Three problems the product solves (show these on the Overview empty state / About page)
1. **Log overload:** modern apps emit thousands of log lines; developers manually sift through logs, metrics, network and DB activity.
2. **Detection without explanation:** traditional monitoring flags abnormal behaviour but not why.
3. **LLMs are too expensive per log:** sending every line to an LLM is slow and costly at scale.

---

## 2. SYSTEM ARCHITECTURE & DATA FLOW

```
 ┌────────────┐   writes logs     ┌──────────────┐
 │  demo_app  │ ────────────────► │ shared volume │ (/logs/app.log, /logs/changes.log)
 │ (the "shop"│                   └──────┬───────┘
 │  we break) │ ◄── /_fault/*            │ tail
 │            │ ──► /_metrics            ▼
 └─────▲──────┘                 ┌─────────────────┐
       │ HTTP traffic           │   COPILOT (API)  │
 ┌─────┴──────┐                 │ 1 Collector      │  tail files → parse
 │  loadgen   │                 │ 2 Parser (Drain3)│  line → template_id
 └────────────┘                 │ 3 Windower       │  10 s feature vectors
                                │ 4 Detector (HST) │  anomaly score / window
                                │ 5 Incident Mgr   │  group → incidents
                                │ 6 Metrics Sampler│  psutil/TCP/DB → DB
                                │ 7 AI RCA Agent   │  LLM + tools (only for
                                │                  │  significant incidents)
                                │ 8 REST + WebSocket│
                                └───┬─────────┬────┘
                         PostgreSQL ◄┘         └──► React dashboard (nginx)
```

**Pipeline per log line:** tail → regex parse → Drain3 mask+mine → store row → feed current 10-second window.
**Pipeline per window (every 10 s):** close window → build feature vector → HST score (+ rule score) → store score → push WebSocket event → incident manager update → maybe trigger RCA.

---

## 3. TECH STACK (fixed — do not substitute)

| Layer | Choice |
|---|---|
| Backend / API | Python 3.12, FastAPI, Uvicorn, Pydantic v2, WebSockets (FastAPI native) |
| Database | PostgreSQL 16, `psycopg[binary,pool]` v3 (sync pool, used via `asyncio.to_thread` or background threads), SQL schema files (no ORM) |
| Log template mining | `drain3` (with `FilePersistence`) |
| Anomaly detection | `river` → `river.anomaly.HalfSpaceTrees` |
| System/network monitoring | `psutil`, Linux `/proc` (`/proc/net/tcp`, `/proc/net/tcp6`, `/proc/net/snmp`, `/proc/meminfo`), `ss` (iproute2) |
| Generative AI | `anthropic` Python SDK, tool/function calling, model from `ANTHROPIC_MODEL` env (default `claude-sonnet-5-5`) |
| Demo app | FastAPI + psycopg pool |
| Load generator | Python `httpx` asyncio |
| Frontend | React 18 + TypeScript (strict) + Vite + Tailwind CSS 3 + Recharts + React Router 6 + TanStack Query 5 + lucide-react icons; served by nginx |
| Testing | pytest (backend), Vitest + React Testing Library (frontend, basic), a shell smoke test |
| Packaging | Docker + Docker Compose v2, Makefile |

---

## 4. REPOSITORY STRUCTURE (create exactly these)

```
incident-copilot/
├── README.md
├── Makefile
├── docker-compose.yml
├── .env.example
├── .gitignore
├── docs/
│   ├── ARCHITECTURE.md        (mermaid diagrams: flow, sequence of an incident, ER diagram)
│   ├── API.md                 (every REST + WS message with example JSON)
│   ├── DEMO_SCRIPT.md         (minute-by-minute live demo script, with talking points)
│   ├── EVALUATION.md          (method, metrics definitions, how to run, results template)
│   ├── ASSUMPTIONS.md
│   └── BUILD_REPORT.md
├── demo_app/
│   ├── Dockerfile  requirements.txt  main.py  faults.py  metrics.py
├── loadgen/
│   ├── Dockerfile  requirements.txt  loadgen.py
├── copilot/
│   ├── Dockerfile  requirements.txt  pytest.ini
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py             (FastAPI app, lifespan wiring, routers)
│   │   ├── config.py           (all env vars + runtime-mutable settings object)
│   │   ├── db.py               (pool, helpers)
│   │   ├── schema.sql
│   │   ├── models.py           (Pydantic models)
│   │   ├── events.py           (in-process pub/sub → WebSocket broadcast)
│   │   ├── pipeline/
│   │   │   ├── parser.py       (line regex, field extraction, Drain3)
│   │   │   ├── collector.py    (file tailers, rotation-safe)
│   │   │   ├── windower.py     (10 s windows, feature vectors)
│   │   │   ├── detector.py     (HST + rule score + adaptive threshold + warm-up)
│   │   │   ├── incidents.py    (incident state machine, severity, summary builder)
│   │   │   └── baseline.py     (per-template baseline rates)
│   │   ├── monitoring/
│   │   │   ├── sampler.py      (metrics sampler thread)
│   │   │   ├── system.py       (psutil + /proc readers)
│   │   │   ├── tcp.py          (TCP state counts from /proc/net/tcp*, `ss` fallback)
│   │   │   └── dbstats.py      (pg_stat_activity, locks, db size)
│   │   ├── agent/
│   │   │   ├── rca.py          (orchestrator, trigger policy, cooldown)
│   │   │   ├── llm_client.py   (live / cached / mock modes)
│   │   │   ├── tools.py        (evidence tool implementations + JSON schemas)
│   │   │   ├── prompts.py      (system prompt text)
│   │   │   ├── mock_analyzer.py(deterministic rule-based RCA from evidence)
│   │   │   └── fixtures/       (one cached RCA JSON per fault: cpu, memleak, pool_exhaust, bad_deploy, slow_db, tcp_leak)
│   │   └── api/
│   │       ├── routes_core.py  (health, stats, savings, settings)
│   │       ├── routes_incidents.py
│   │       ├── routes_logs.py  (logs, templates)
│   │       ├── routes_metrics.py
│   │       ├── routes_faults.py(proxy to demo_app)
│   │       ├── routes_eval.py
│   │       └── ws.py           (/ws endpoint)
│   └── tests/ (see Section 16)
├── frontend/
│   ├── Dockerfile  nginx.conf  package.json  tsconfig.json  vite.config.ts
│   ├── tailwind.config.ts  postcss.config.js  index.html
│   └── src/ (see Section 12)
├── scripts/
│   ├── fault.sh                (CLI: ./scripts/fault.sh <name> on|off)
│   ├── evaluate.py             (evaluation harness)
│   ├── smoke_test.sh
│   └── seed_demo.py            (optional: pre-fills 15 min of healthy history so charts aren't empty)
└── results/                    (evaluation outputs, gitignored except .gitkeep)
```

---

## 5. DOCKER COMPOSE (services, ports, volumes)

| Service | Image/Build | Port | Notes |
|---|---|---|---|
| `db` | `postgres:16` | host `${DB_HOST_PORT:-5433}` → container 5432 (the container-internal address stays `db:5432`; host port 5433 avoids clashing with a PostgreSQL already installed on the laptop) | user/pass/db = `copilot`; mounts `copilot/app/schema.sql` into `/docker-entrypoint-initdb.d/`; healthcheck `pg_isready`; volume `pgdata` |
| `demo_app` | `./demo_app` | 8001 | env `DATABASE_URL`, `LOG_FILE=/logs/app.log`, `POOL_SIZE=5`; installs `iproute2`; `mem_limit: 1g` (protects the laptop from the memory-leak fault); volume `applogs:/logs`; depends on db healthy; healthcheck `/health` |
| `loadgen` | `./loadgen` | – | `TARGET=http://demo_app:8001`, `RPS=8`; depends on demo_app healthy; restart `unless-stopped` |
| `copilot` | `./copilot` | 8000 | env `DATABASE_URL`, `LOG_FILE`, `CHANGES_FILE=/logs/changes.log`, `DEMO_APP_URL=http://demo_app:8001`, `LLM_MODE`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`; volumes `applogs:/logs:ro`, `copilot_data:/data` (Drain3 state); healthcheck `/api/health` |
| `frontend` | `./frontend` (multi-stage: node build → nginx) | 3000 → 80 | nginx proxies `/api/` and `/ws` to `copilot:8000` (with WebSocket upgrade headers); SPA fallback to `index.html` |

`.env.example` must list: `LLM_MODE=mock` (values `live|cached|mock`), `ANTHROPIC_API_KEY=`, `ANTHROPIC_MODEL=claude-sonnet-5-5`, `RPS=8`, `POOL_SIZE=5`, `WINDOW_SECONDS=10`, `WARMUP_WINDOWS=24`, `DB_HOST_PORT=5433`, `MAX_FAULT_SECONDS=300`. All defaults must work with no `.env` file at all (use `${VAR:-default}` in compose).

Makefile targets: `up`, `down`, `reset` (down -v), `logs`, `test`, `smoke`, `eval`, `seed`, `fmt`, `lint`.

---

## 6. DATABASE SCHEMA (`copilot/app/schema.sql`, idempotent `CREATE ... IF NOT EXISTS`)

```sql
logs(id BIGSERIAL PK, ts TIMESTAMPTZ NOT NULL, level TEXT NOT NULL, service TEXT NOT NULL,
     message TEXT NOT NULL, template_id INT NOT NULL, method TEXT, path TEXT,
     status INT, latency_ms INT);
  indexes: (ts), (template_id, ts), (level, ts)

templates(template_id INT PK, template TEXT NOT NULL, first_seen TIMESTAMPTZ DEFAULT now(),
          last_seen TIMESTAMPTZ DEFAULT now(), count BIGINT DEFAULT 0, level_hint TEXT);

template_baselines(template_id INT PK, mean_per_window DOUBLE PRECISION, m2 DOUBLE PRECISION,
                   n INT, updated_at TIMESTAMPTZ);

window_scores(ts TIMESTAMPTZ PK /* window start */, hst_score DOUBLE PRECISION, rule_score DOUBLE PRECISION,
              score DOUBLE PRECISION, threshold DOUBLE PRECISION, is_anomaly BOOLEAN, warmup BOOLEAN,
              features JSONB, log_count INT, error_count INT, new_templates INT);

incidents(id BIGSERIAL PK, started_at TIMESTAMPTZ NOT NULL, ended_at TIMESTAMPTZ,
          status TEXT NOT NULL DEFAULT 'open'   -- open | resolved
          , severity TEXT NOT NULL DEFAULT 'low' -- low|medium|high|critical
          , peak_score DOUBLE PRECISION, anomalous_windows INT DEFAULT 0, error_count INT DEFAULT 0,
          title TEXT, summary JSONB, rca_status TEXT NOT NULL DEFAULT 'none'
          -- none|queued|running|done|failed|skipped
          , rca JSONB, rca_started_at TIMESTAMPTZ, rca_finished_at TIMESTAMPTZ,
          rca_model TEXT, rca_mode TEXT, tokens_in INT DEFAULT 0, tokens_out INT DEFAULT 0,
          est_cost_usd NUMERIC(10,5) DEFAULT 0);
  indexes: (started_at), (status)

incident_windows(incident_id BIGINT REFERENCES incidents(id) ON DELETE CASCADE, ts TIMESTAMPTZ,
                 score DOUBLE PRECISION, PRIMARY KEY (incident_id, ts));

rca_steps(id BIGSERIAL PK, incident_id BIGINT REFERENCES incidents(id) ON DELETE CASCADE,
          idx INT, kind TEXT /* tool_call|tool_result|thought|final */, tool TEXT,
          input JSONB, output_summary TEXT, ts TIMESTAMPTZ DEFAULT now());

metrics_samples(ts TIMESTAMPTZ NOT NULL, source TEXT NOT NULL /* demo_app|copilot_host */,
                cpu_pct REAL, mem_pct REAL, mem_rss_mb REAL, threads INT, load1 REAL,
                tcp JSONB /* {ESTABLISHED:n, TIME_WAIT:n, CLOSE_WAIT:n, ...} */,
                pool JSONB /* {size, in_use, waiting} */, extra JSONB);
  index (ts)

db_samples(ts TIMESTAMPTZ NOT NULL, active INT, idle INT, idle_in_tx INT, waiting_locks INT,
           longest_query_s REAL, sample_queries JSONB);
  index (ts)

changes(id BIGSERIAL PK, ts TIMESTAMPTZ NOT NULL, text TEXT NOT NULL);  -- ingested from changes.log

products(id SERIAL PRIMARY KEY, name TEXT NOT NULL, price INT NOT NULL);  -- demo shop table; also created idempotently by demo_app on startup

eval_runs(id BIGSERIAL PK, created_at TIMESTAMPTZ DEFAULT now(), report JSONB);

llm_usage(id BIGSERIAL PK, ts TIMESTAMPTZ DEFAULT now(), incident_id BIGINT, mode TEXT, model TEXT,
          tokens_in INT, tokens_out INT, est_cost_usd NUMERIC(10,5), latency_ms INT);

app_counters(key TEXT PRIMARY KEY, value BIGINT NOT NULL DEFAULT 0);
  -- keys: logs_processed, windows_scored, llm_calls, incidents_opened
```

Data retention: a background job every 10 min deletes `logs` older than 24 h, `metrics_samples`/`db_samples` older than 24 h, and `window_scores` older than 48 h. Incidents are never deleted.

---

## 7. DEMO APPLICATION & FAULT INJECTION (`demo_app/`)

Purpose: a realistic service that Incident Copilot watches, which we can break on demand and recover reproducibly.

### 7.1 Endpoints
- `GET /health` → `{ok:true}`
- `GET /products?user=<int>` → 10 products from Postgres. On startup `demo_app` runs `CREATE TABLE IF NOT EXISTS products(...)` and seeds exactly 50 rows only if the table is empty (idempotent, safe to restart)
- `POST /checkout?user=<int>` → does `SELECT 1` through the pool; success returns `{status:"paid"}`
- `GET /_metrics` → JSON: process CPU % (psutil `Process().cpu_percent`), RSS MB, system mem %, thread count, load1, TCP state counts (parsed from `/proc/net/tcp` + `/proc/net/tcp6`), pool stats `{size, in_use, waiting}`, `faults` (which are active), `uptime_s`
- `POST /_fault/{name}/{on|off}` → toggles a fault (below). Returns `{fault, action, active:[...]}`
- `GET /_fault` → list with active state

### 7.2 Log format (single line, UTC, written to `/logs/app.log` and stdout)
```
2026-11-14T10:00:00.123Z INFO shop GET /products 200 12ms user=42
2026-11-14T10:00:01.001Z ERROR shop db error: PoolTimeout
2026-11-14T10:00:02.000Z WARNING shop long-running report job holding connections count=5
```
Pattern: `<ISO8601 with ms and Z> <LEVEL> <service> <message>`. Request lines are exactly `<METHOD> <path> <status> <latency>ms user=<id>`.

### 7.3 Changes log (`/logs/changes.log`)
Each fault ON/OFF appends `<ISO8601Z> <text>` (e.g. `deploy v1.4.2 released (checkout refactor)`, `rollback to v1.4.1`). This is the "recent changes" data source; the Copilot ingests it into the `changes` table.

### 7.4 Six faults (names are API identifiers)

| Name | Mechanism | Visible symptoms (what the AI should find) |
|---|---|---|
| `cpu` | 2 busy-loop threads (until OFF) + log `worker threads busy-looping` | CPU % high, latency up on all endpoints, log warning, no errors |
| `memleak` | thread allocates 5 MB every second up to **100 entries (500 MB hard cap)**, logs `cache size growing entries=N` every second | RSS climbing steadily, memory % up, repeating warning template |
| `pool_exhaust` | acquires all `POOL_SIZE` connections and holds them; logs `long-running report job holding connections count=N`; writes change `connection leak introduced in report job` | `db error: PoolTimeout` ERROR logs, 503s on both endpoints, pool `in_use == size`, Postgres shows idle/idle-in-transaction connections |
| `bad_deploy` | 60% of `POST /checkout` raise `NullPointer in CheckoutHandler order_id=N` (500); logs `deploy event version=v1.4.2`; writes change `deploy v1.4.2 released (checkout refactor)` | 500s only on `/checkout`, new ERROR template, a change record seconds before the incident starts |
| `slow_db` | `SELECT pg_sleep(1.5)` inside `/products`; writes change `DB maintenance: vacuum full started` | latency 1.5 s+ on `/products`, active long queries in `pg_stat_activity` showing `pg_sleep`, CPU normal |
| `tcp_leak` | `demo_app` itself runs a tiny **TCP sink server** (background thread listening on `127.0.0.1:9099`, accepts connections and holds them open without reading or closing; no extra Docker service needed). The fault opens 300 client sockets to the sink one every ~100 ms and keeps them open, logging `upstream connection opened count=N` every second and `upstream timeout host=sink` warnings. OFF closes all client and server-side sockets. Because both ends live in the container, `/proc/net/tcp` shows ~600 ESTABLISHED entries | ESTABLISHED count spike, new warning templates, no DB symptoms |

OFF must fully recover (stop threads, free memory, return connections, close sockets). Faults may also auto-revert: `POST /_fault/{name}/on?duration=120` auto-turns off after the duration. **Safety cap:** every fault auto-reverts after `MAX_FAULT_SECONDS` (default 300) even if no duration is given, and the UI defaults to 120 s. `memleak` must free all memory immediately on OFF (clear list, `gc.collect()`). Test the `memleak` and `cpu` faults with short durations (≤ 60 s) first.

### 7.5 Load generator
Poisson arrivals at `RPS` (default 8), 75% `GET /products`, 25% `POST /checkout`, random `user` 1–200, swallow errors, log nothing noisy. `RPS` changeable via `POST` is NOT required.

---

## 8. BACKEND PIPELINE — EXACT BEHAVIOUR

### 8.1 Collector (`collector.py`)
- Tail `LOG_FILE` from the **end** on first start unless `INGEST_FROM_START=true`; handle the file not existing yet (retry every 1 s), truncation and rotation (inode change); read complete lines only; poll every 0.5 s.
- Also tail `CHANGES_FILE`: each line → insert into `changes`, publish `change` event.
- Batch-insert logs; update `templates` counts with `ON CONFLICT DO UPDATE`; increment `app_counters.logs_processed`.
- Expose `lines_seen`, `last_line_ts`, `lag_seconds` for `/api/health`.

### 8.2 Parser (`parser.py`)
- Regex `^(?P<ts>\S+)\s+(?P<level>[A-Z]+)\s+(?P<service>\S+)\s+(?P<msg>.*)$`; unparsable lines are counted (`parse_errors` counter) and skipped; never crash.
- Extract HTTP fields via `^(?P<method>GET|POST|PUT|DELETE|PATCH) (?P<path>\S+) (?P<status>\d{3}) (?P<lat>\d+)ms` → `method, path, status, latency_ms`.
- Drain3 config: `drain_sim_th=0.5`, `drain_depth=4`, `max_clusters=1000`, masking instructions: `user=\d+→user=<ID>`, `order_id=\d+→order_id=<ID>`, `\b\d+ms\b→<MS>`, `\bcount=\d+→count=<NUM>`, `entries=\d+→entries=<NUM>`, `\b\d+\b→<NUM>`. Persist state with `FilePersistence('/data/drain3_state.bin')`; reload on startup.
- Return `ParsedLog` with `is_new_template` (cluster_created) and `template_id`, `template`.
- A template's `level_hint` is the highest level seen for it.

### 8.3 Windower (`windower.py`)
- Fixed windows of `WINDOW_SECONDS=10`, aligned to wall-clock multiples of 10 s, assigned by the log's own timestamp. A window closes when wall-clock time > `window_end + 2 s` grace. **Empty windows are still emitted** (volume 0) so outages are detected.
- Feature vector, **every value clipped to [0, 1]** (required by HST):
  - `b0..b31`: for each template, bucket = `template_id % 32`; value = bucket_count / max(total_logs, 1)
  - `volume`: `min(total_logs / VOLUME_CAP, 1)` with `VOLUME_CAP=200`
  - `error_rate`: ERROR+CRITICAL / total
  - `warn_rate`: WARNING / total
  - `http_5xx_rate`: 5xx / HTTP-lines in window
  - `latency_p95`: `min(p95_latency_ms / 5000, 1)` (0 if no HTTP lines)
  - `new_templates`: `min(new_template_count / 5, 1)`
  - `distinct_templates`: `min(distinct / 20, 1)`
- Window object also carries raw `log_count, error_count, new_templates, template_counts{id:count}, p95_ms, status_counts`.
- Publish a `log_rate` WebSocket event per window.

### 8.4 Detector (`detector.py`)
- `HalfSpaceTrees(n_trees=25, height=15, window_size=250, seed=42)` (default limits 0–1).
- **Warm-up:** the first `WARMUP_WINDOWS=24` windows (≈4 min) only `learn_one` (scores stored with `warmup=true`, never anomalous). Expose warm-up progress for the UI.
- After warm-up each window: `hst = model.score_one(x)`.
- **Rule score** (robustness for demo reliability): `rule = clip(max(error_rate*2, http_5xx_rate*2, 1.0 if volume==0 and prior_volume>0.05 else 0, latency_p95_jump), 0, 1)`, where `latency_p95_jump = clip((p95_ms - baseline_p95_ms)/3000, 0, 1)` using a rolling median p95 of healthy windows.
- `score = max(hst, rule)`.
- **Adaptive threshold:** `threshold = max(MIN_THRESHOLD, mean + 3*std)` of the last 120 **non-anomalous** scores; `MIN_THRESHOLD=0.65` (runtime-editable in Settings). `is_anomaly = score >= threshold`.
- **Anti-poisoning:** call `learn_one` only on non-anomalous windows (and always during warm-up).
- Persist every window into `window_scores`; publish `window_score` event `{ts, score, hst_score, rule_score, threshold, is_anomaly, warmup, log_count, error_count}`.
- `POST /api/detector/reset` clears the model and restarts warm-up.
- Update `template_baselines` (Welford mean/variance of per-window counts) from non-anomalous windows only.

### 8.5 Incident manager (`incidents.py`)
State machine evaluated once per window:
- **Open:** after `OPEN_MIN_ANOMALOUS=2` anomalous windows within `MERGE_GAP_SECONDS=60`, create an incident (`status=open`, `started_at` = first anomalous window start). Publish `incident_opened`.
- **Update:** each further anomalous window within the merge gap is attached (`incident_windows`), updating `peak_score`, `anomalous_windows`, `error_count`, severity, summary. Publish `incident_updated`.
- **Close:** `QUIET_WINDOWS=6` consecutive non-anomalous windows → `status=resolved`, `ended_at` set. Publish `incident_closed`. If an anomaly arrives within `MERGE_GAP_SECONDS` after closing, **reopen** the same incident instead of creating a new one.
- **Severity** (re-evaluated each update): points = `peak_score≥0.8 →2 else 1` + `anomalous_windows≥3 →1` + `≥9 →1 more` + `error_count≥20 →1` + `http_5xx_rate max≥0.3 →1`; mapping: ≤1 low, 2 medium, 3 high, ≥4 critical. Severity never decreases while open.
- **Title** auto-generated, e.g. `Error spike on POST /checkout` or `Latency anomaly on GET /products` or `Log volume drop` or `New error pattern detected` — chosen from the dominant signal.
- **Summary JSON** (stored in `incidents.summary`, used by agent and UI):
  `{window_start, window_end, top_templates:[{template_id, template, baseline_per_window, now_per_window, ratio, is_new}], error_samples:[3 distinct recent ERROR messages], affected_endpoints:[{path, error_rate, p95_ms}], status_breakdown:{...}, change_events:[...within -10 min..+end], signals:[...]}`.
- **RCA trigger policy** (in `agent/rca.py`): trigger when `severity ≥ RCA_MIN_SEVERITY (default medium)` AND `anomalous_windows ≥ 3` AND `rca_status == none`; run once per incident; re-run automatically only if severity escalates by ≥1 level after the first RCA completed (max 2 automatic runs); a global cooldown of 60 s between LLM calls; `POST /api/incidents/{id}/analyze` always allowed manually. Incidents below the threshold get `rca_status=skipped` (this feeds the "LLM calls saved" metric).

### 8.6 Metrics sampler (`monitoring/sampler.py`)
Every 5 s (background thread):
1. `GET DEMO_APP_URL/_metrics` → `metrics_samples(source='demo_app')`.
2. Copilot-host metrics via psutil (cpu, mem, load) → `source='copilot_host'`.
3. DB stats via `pg_stat_activity` (counts by state, idle-in-transaction, waiting locks, longest active query seconds, up to 5 sample queries truncated to 200 chars) → `db_samples`.
4. Publish `metrics` event with the latest demo_app + db sample.
Failures (demo_app unreachable) must be tolerated: store a sample with nulls and `extra={"error":...}`.

### 8.7 Counters & savings (`GET /api/savings`)
`{logs_processed, llm_calls, windows_scored, incidents_opened, incidents_analyzed, incidents_skipped, naive_llm_calls (= logs_processed, one per log), naive_batched_calls (= ceil(logs_processed/20)), reduction_vs_per_log_pct, tokens_in, tokens_out, est_cost_usd, est_naive_cost_usd}`. Naive cost estimate uses an assumed 150 input tokens + 100 output tokens per log at the same per-token price as the configured model (prices configurable constants in `config.py`).

---

## 9. AI ROOT-CAUSE AGENT

### 9.1 Modes (`LLM_MODE`)
- `live`: real Anthropic API tool-calling loop (requires `ANTHROPIC_API_KEY`; if missing, fall back to `mock` and show a banner in the UI).
- `cached`: returns the fixture JSON for the best-matching fault signature while still **executing the evidence tools for real** and streaming realistic `rca_steps` (so the UI behaves identically).
- `mock`: deterministic rule-based analyzer (`mock_analyzer.py`) that derives the RCA from real evidence. This is the default and must produce correct results for all six faults.

### 9.2 Tool-calling loop (live mode)
- Max 8 tool-use iterations, `max_tokens=1500` per turn, temperature 0.
- The system prompt (`prompts.py`) must instruct: you are an SRE incident analyst; investigate using tools; never guess; every claim in the final answer must cite evidence you retrieved; if evidence conflicts or is thin, lower confidence and say what is missing; prefer the earliest anomalous signal; check recent changes; finish by calling `submit_root_cause`.
- Each tool call and result summary is stored in `rca_steps` and broadcast as `rca_step` events so the dashboard shows live progress.

### 9.3 Evidence tools (`tools.py`, each with a JSON schema, a strict timeout, and output truncated to ≤ 2 KB)
| Tool | Args | Returns |
|---|---|---|
| `get_incident_overview` | `incident_id` | summary JSON from 8.5 |
| `get_log_samples` | `incident_id, level?, template_id?, limit≤20` | sample raw messages with timestamps |
| `get_template_trends` | `incident_id, top_n≤10` | templates with baseline vs incident rate, new flags |
| `get_system_metrics` | `incident_id, source?` | min/avg/max/trend of CPU, memory %, RSS, threads vs the 10 minutes before the incident |
| `get_tcp_stats` | `incident_id` | TCP state counts before vs during (ESTABLISHED, TIME_WAIT, CLOSE_WAIT…) and `ss -s` summary if available |
| `get_db_stats` | `incident_id` | pg_stat_activity state counts, longest query, sample queries, pool stats before vs during |
| `get_recent_changes` | `incident_id, minutes_before≤60` | rows from `changes` in the window |
| `get_endpoint_health` | `incident_id` | per-path request count, error rate, p50/p95 latency before vs during |
| `submit_root_cause` | structured result below | terminates the loop |

### 9.4 Final output schema (validated with Pydantic; one repair retry on invalid output; then `rca_status=failed`)
```json
{
  "root_cause": "string, one sentence",
  "category": "cpu_saturation | memory_leak | db_connection_pool_exhaustion | slow_database | bad_deployment | network_tcp_leak | dependency_failure | unknown",
  "confidence": 0.0,
  "summary": "2–3 sentence plain-English explanation",
  "evidence": [{"source": "logs|metrics|tcp|db|changes|endpoints", "observation": "string", "supports": "string"}],
  "timeline": [{"ts": "ISO8601", "event": "string"}],
  "blast_radius": "which endpoints/users affected",
  "ruled_out": ["string"],
  "remediation": [{"priority": 1, "action": "string", "command": "optional string"}],
  "missing_information": ["string"]
}
```
Confidence rules enforced in code after the model returns: cap at 0.6 if `< 2` distinct evidence sources; cap at 0.5 if `category == unknown`; round to 2 decimals. Store tokens, latency and estimated cost in `incidents` and `llm_usage`.

### 9.5 Mock analyzer rules (must match demo faults)
Evaluate evidence in order and score each category; choose the highest; confidence = 0.55 + 0.1 × (number of corroborating sources, max 4), capped 0.95:
- `db_connection_pool_exhaustion`: PoolTimeout errors present + pool in_use ≥ size − 0 + 503s + change/log "holding connections".
- `bad_deployment`: errors concentrated on one path + new ERROR template + a deploy change within 10 min before start.
- `cpu_saturation`: CPU ≥ 80% (or ≥ 3× pre-incident) + latency up on all paths + no error template.
- `memory_leak`: RSS monotonically increasing ≥ 100 MB over the incident + repeating "cache size growing" warning.
- `slow_database`: latency up on DB paths + long-running `pg_sleep`/active query ≥ 1 s + CPU normal + DB maintenance change.
- `network_tcp_leak`: ESTABLISHED ≥ 5× baseline + "upstream connection opened" template.
Remediation text is category-specific (rollback command, restart/limit pool and close connections in the report job, profile and cap threads, find allocation/cap cache, kill long queries and pause maintenance, fix connection handling/set timeouts). Evidence entries are generated from the actual measured numbers.

### 9.6 Cached fixtures
`agent/fixtures/<fault>.json` — full valid outputs matching the schema for the six faults, used when `LLM_MODE=cached`.

---

## 10. REST API (all under `/api`, JSON, CORS allowed for the frontend origin)

| Method & path | Purpose |
|---|---|
| `GET /health` | `{ok, db, collector:{lines_seen, lag_seconds}, detector:{state:"warming_up|ready", warmup_progress:0..1, windows_scored}, llm_mode, version}` |
| `GET /stats?minutes=30` | log counts per window/minute by level, current score, threshold |
| `GET /savings` | see 8.7 |
| `GET /scores?minutes=30` | list of `window_scores` |
| `GET /incidents?status=&severity=&limit=&offset=` | paginated list |
| `GET /incidents/{id}` | full incident incl. summary, rca, windows |
| `GET /incidents/{id}/steps` | `rca_steps` |
| `GET /incidents/{id}/metrics` | metrics + db samples + tcp for the window −5 min…+end |
| `GET /incidents/{id}/logs?level=&limit=` | logs inside the window |
| `POST /incidents/{id}/analyze` | trigger/re-run RCA (202) |
| `POST /incidents/{id}/resolve` | manual close |
| `GET /logs?level=&q=&template_id=&from=&to=&limit=&offset=` | search logs |
| `GET /templates?limit=&sort=count|recent|new` | templates with counts, first/last seen, `is_new` (first seen in last 15 min) |
| `GET /metrics/latest` | latest demo_app + db sample |
| `GET /metrics/series?minutes=30` | time series |
| `GET /changes?minutes=120` | recent changes |
| `GET /faults` | proxy: faults and active state |
| `POST /faults/{name}/{on|off}?duration=` | proxy to demo_app; also records a `changes`-independent `fault_events` log line in Copilot logs for the evaluator |
| `POST /detector/reset` | restart warm-up |
| `GET/PATCH /settings` | runtime settings: `min_threshold, rca_min_severity, llm_mode, window_seconds (read-only), quiet_windows, open_min_anomalous` |
| `GET /evaluation/latest`, `POST /evaluation/run` body `{"mode":"quick|standard|full"}` (starts `scripts/evaluate.py` logic in a background task; 409 if already running), `GET /evaluation/status` | evaluation |

All error responses: `{"error": {"code": "string", "message": "string"}}` with correct HTTP codes. Use Pydantic response models for every endpoint.

### WebSocket `/ws`
On connect send `{"type":"hello","data":{...health...}}`. Event envelope `{"type": "...", "ts": "ISO8601", "data": {...}}`. Types: `log_rate`, `window_score`, `incident_opened`, `incident_updated`, `incident_closed`, `rca_started`, `rca_step`, `rca_completed`, `rca_failed`, `metrics`, `change`, `fault_changed`, `savings`, `detector_state`. Server heartbeat every 15 s (`ping`). Support many clients; drop dead sockets; backpressure-safe (bounded queue per client, drop oldest).

---

## 11. DESIGN SYSTEM (use exactly)

**Theme:** dark, "mission-control" look. Default dark; also provide a light theme toggle (stored in memory/state only, no localStorage).

| Token | Hex | Use |
|---|---|---|
| `bg` | `#0B1020` | app background |
| `surface` | `#121A2F` | cards |
| `surface-2` | `#1A2440` | raised/hover, table header |
| `border` | `#26325A` | borders, dividers |
| `text` | `#E6EAF5` | primary text |
| `muted` | `#8A94B8` | secondary text |
| `primary` | `#6C8CFF` | links, active nav, primary buttons |
| `accent-cyan` | `#22D3EE` | log volume / info series |
| `ai` | `#A78BFA` | everything AI-related (analysis card, agent steps, badges) |
| `ok` | `#34D399` | healthy, resolved, low |
| `warn` | `#FBBF24` | medium, warnings |
| `high` | `#FB923C` | high severity |
| `crit` | `#F87171` | critical, errors, anomalies |

Severity badge colors: low `ok`, medium `warn`, high `high`, critical `crit` (badge = 15% tinted background + solid text + 1 px border of same color). Level colors: INFO `accent-cyan`, WARNING `warn`, ERROR `crit`, CRITICAL `#FF4D6D`. Charts: anomaly score line `primary`, threshold dashed `warn`, incident bands `crit` at 12% opacity, volume area `accent-cyan` at 25% opacity.
**Typography:** Inter (UI), JetBrains Mono (logs, templates, commands) — self-host via `@fontsource` packages (no CDN). Sizes: 12 / 14 / 16 / 20 / 28.
**Shape & spacing:** radius 12 px cards, 8 px controls; 8-pt spacing grid; cards have 1 px `border` and subtle shadow `0 4px 24px rgba(0,0,0,.25)`.
**Motion:** 150 ms ease for hover/focus; new incident card slides in; running-agent step list animates item by item; pulse dot for live connection; respect `prefers-reduced-motion`.
**Accessibility:** WCAG AA contrast, visible focus rings (`primary`), aria-labels on icon buttons, charts have text summaries, keyboard navigable.
**Responsive:** sidebar collapses to icon rail < 1024 px and to a top drawer < 640 px; grids reflow; tables scroll horizontally in their own container.

---

## 12. FRONTEND (`frontend/src/`)

Structure: `main.tsx, App.tsx, routes.tsx, api/client.ts (typed fetch), api/types.ts, hooks/useWebSocket.ts (auto-reconnect with backoff, connection state), hooks/useLiveStore.ts (rolling buffers for scores/volume/metrics, last 30 min), components/…, pages/…, lib/format.ts (time, durations, numbers), styles/index.css`.

**Global layout:** left sidebar (240 px) with logo (shield-pulse icon + "Incident Copilot"), nav: Overview, Incidents (with open-count badge), Log Explorer, Templates, Demo Control, Evaluation, Settings, About; top bar (64 px): page title, **live connection pill** (green pulse "Live" / amber "Reconnecting…" / red "Offline"), detector state chip ("Warming up 62%" with mini progress / "Monitoring"), LLM mode chip (`LIVE`/`CACHED`/`MOCK`), theme toggle. A red banner appears under the top bar while any incident is open.

### Pages
1. **Overview `/`**
   - KPI row (5 cards): *Logs/min* (sparkline), *Anomaly score now* (value + status color), *Open incidents*, *Total logs processed*, *LLM calls* with caption `"saved X% vs per-log LLM"`.
   - Warm-up panel (only while warming): progress bar + explanation text.
   - Big chart "Anomaly score": score line, dashed threshold, red shaded bands for incident ranges, tooltip with score/threshold/log count; time range selector 5/15/30 min.
   - Chart "Log volume by level" (stacked area INFO/WARN/ERROR) and chart "Latency p95 & 5xx rate" (dual axis).
   - "Live incident feed" (latest 5; click → detail; entries slide in on WebSocket event).
   - "Cost savings" card: horizontal comparison bars (Incident Copilot vs per-log LLM vs batched LLM) showing calls and estimated $.
   - "System health" mini-cards: CPU %, memory MB, TCP ESTABLISHED, DB connections (from latest metrics).
2. **Incidents `/incidents`**: filter bar (status, severity, text), table (ID, title, severity badge, status, started, duration, peak score, windows, RCA status chip, root-cause category chip), pagination, row click → detail, empty state illustration + text "No incidents yet — go to Demo Control and break something."
3. **Incident Detail `/incidents/:id`**
   - Header: title, severity badge, status, started/ended, duration, buttons *Analyze with AI / Re-run analysis*, *Mark resolved*.
   - Timeline strip with the incident span and fault/change markers.
   - Score chart for window −5 min … +5 min after end with the incident band.
   - **Template changes table:** template (mono), baseline/window, now/window, ratio ×, `NEW` badge; sortable.
   - **Error samples** panel (mono, level-colored).
   - **Endpoint health** table (path, requests, error %, p50, p95, before → during).
   - **System evidence** grid of 4 small charts: CPU %, memory RSS MB, TCP states (stacked), DB connections by state; each with "before / during" annotation.
   - **Recent changes** list with relative time ("deploy v1.4.2 released — 12 s before incident").
   - **AI Analysis card** (purple `ai` accent, glow border): states —
     *Not analyzed* (explains why: "below severity threshold" or "waiting for ≥3 anomalous windows"; button to run anyway) → *Investigating* (live ordered list of agent steps with tool name, args summary, tick when done, spinner on current) → *Completed*: root-cause headline, category chip, **confidence ring gauge** (SVG, color by value), summary text, evidence list with source chips (logs/metrics/tcp/db/changes/endpoints), timeline, blast radius, ruled-out list, **remediation checklist** (numbered, priority tag, copy button on commands in mono block), missing-information list, footer with mode/model, tokens in/out, latency, est. cost → *Failed* (error message + Retry).
4. **Log Explorer `/logs`**: filters (level multi-select, text search, time range, template), virtualized table (time, level chip, message mono, template id chip), "pause live tail" toggle, click row → drawer with full details and sibling template.
5. **Templates `/templates`**: table of Drain3 templates (id, template mono with `<ID>/<NUM>` tokens highlighted, count, first seen, last seen, `NEW` badge, sparkline of last 30 min), sort by count/recent/new.
6. **Demo Control `/demo`**
   - Detector readiness banner (can't inject properly during warm-up; show warning, still allow).
   - 6 fault cards (icon, name, one-line description, expected symptoms, ON/OFF switch, active duration timer, "Auto-revert after" select 60/120/180/300 s).
   - **Guided scenario** button: runs "Bad deploy → detect → AI analysis → rollback" with a stepper UI (1 Inject, 2 Detect, 3 Incident opened, 4 AI investigates, 5 Root cause shown, 6 Recover) that advances from real WebSocket events and shows elapsed seconds per step (this is the live-demo centerpiece).
   - "Reset detector" and "Stop all faults" buttons.
7. **Evaluation `/evaluation`**: a **mode selector (Quick ≈ 25 min / Standard ≈ 50 min / Full ≈ 1 h 15 min, shown as estimates)** + run button with live progress (current fault, run n/N, elapsed), latest report: summary KPIs (detection rate, false alarms/hour, mean detection delay, mean time-to-RCA, RCA accuracy, LLM calls saved %), per-fault table (3 runs each: detected?, delay s, RCA category correct?, confidence), bar charts, baseline comparison table (static-threshold alerting vs Incident Copilot).
8. **Settings `/settings`**: editable threshold slider (0.4–0.95), RCA min severity select, LLM mode select, open-min-anomalous and quiet-windows number inputs, save with toast; read-only values for window size, warm-up windows; version info.
9. **About `/about`**: problem statement (3 problems), architecture diagram (inline SVG built to match Section 2), tech stack chips, team and mentor, university.

**Cross-cutting UI requirements:** skeleton loaders, empty states, error boundaries with retry, toast notifications for incident opened/closed and RCA completed (clickable), relative timestamps updating each second, all times shown in the browser's local time with UTC in tooltip, number formatting, copy-to-clipboard feedback.

**Frontend build/serving:** `npm run build` must succeed with zero TypeScript errors and zero ESLint errors; nginx gzip on; API base path is relative (`/api`, `/ws`) so no CORS config is needed in production.

---

## 13. EVALUATION HARNESS (`scripts/evaluate.py` + `/api/evaluation/*`)

Goal: produce the numbers for the project report. A full evaluation is long, so three modes exist (do not confuse them with the smoke test, which is a ~10 min pass/fail check, and with unit tests):

| Mode | Faults × runs | Healthy observation | Approx. time | Use |
|---|---|---|---|---|
| `quick` (default) | 6 × 1 | 1 min | ≈ 25 min | development, rehearsal |
| `standard` | 6 × 2 | 3 min | ≈ 50 min | team review |
| `full` | 6 × 3 | 5 min | ≈ 1 h 15 min | final report numbers |

Each fault run uses a recovery wait of ≥ 90 s (full: ≥ 3 min) so incidents close before the next injection.
1. Ensure detector is `ready`; if not, wait.
2. **False-alarm test:** observe healthy traffic for `HEALTHY_OBSERVE_MIN` (default 5) minutes; count incidents opened → `false_alarms_per_hour`.
3. **Fault runs:** for each fault in `[cpu, memleak, pool_exhaust, bad_deploy, slow_db, tcp_leak]` × `RUNS=3`: record `t_inject`; poll until an incident opens (timeout 180 s) → `detection_delay_s`; wait for RCA to finish (timeout 120 s) → `time_to_rca_s`; compare `rca.category` to ground truth → `rca_correct`; check keyword hits from the ground-truth list (`evidence`/`root_cause` text contains at least 1 of the fault's keywords) → `keyword_hit`; turn fault OFF; wait until the incident resolves and ≥3 quiet minutes pass.
4. **Baseline comparison** (computed on the same runs from stored data): a static rule "alert if 5xx rate > 10% over 30 s" — report whether it would have fired and its delay; and a "per-log LLM" cost estimate.
5. **Aggregates:** detection rate, mean/median/p95 detection delay, mean time-to-RCA, RCA accuracy (category), LLM calls made vs naive, estimated cost reduction.
6. Save to `eval_runs`, `results/eval_<timestamp>.json` and a Markdown table `results/eval_<timestamp>.md`.
Ground truth: `cpu→cpu_saturation`, `memleak→memory_leak`, `pool_exhaust→db_connection_pool_exhaustion`, `bad_deploy→bad_deployment`, `slow_db→slow_database`, `tcp_leak→network_tcp_leak`.
CLI: `python scripts/evaluate.py --mode quick|standard|full` (optional overrides `--runs N --observe-min M --faults cpu,bad_deploy`). Must be runnable from the host against `localhost` and from the API.

---

## 14. SECURITY, CONFIG & ROBUSTNESS

- Secrets only via env; never log API keys; `.env` gitignored.
- Fault endpoints exist only on the demo app (internal network + host port 8001 for the demo); the Copilot proxy validates fault names against an allow-list.
- Input validation on all query parameters (bounds on limits, minutes, ids); parameterized SQL only.
- Graceful shutdown: stop threads, flush batches, close pool.
- Every background thread/task has try/except with logged errors and automatic continuation; one component failing must not take the API down; `/api/health` reports component status.
- Structured JSON logging for the Copilot itself (it must **not** feed its own logs into the pipeline).
- Timestamps UTC everywhere in the backend.
- LLM calls: timeout 45 s, up to 2 retries with exponential backoff on 429/5xx; on total failure set `rca_status=failed` with the error.

---

## 14b. ENVIRONMENT NOTES (macOS / Windows / Linux laptops)

- All services run as **Linux containers**, so `/proc`, `ss` and psutil behave identically on macOS, Windows (WSL2) and Linux. Do not use host-OS-specific code.
- Apple Silicon: use only multi-arch images (`postgres:16`, `python:3.12-slim`, `node:20-alpine`, `nginx:alpine`). No `platform:` pins.
- Host ports used: **3000** (dashboard), **8000** (API), **8001** (demo app), **5433** (Postgres, mapped to container 5432). If a port is busy the README must explain how to change it via `.env`.
- Docker Desktop needs ≥ 4 GB RAM allocated; `demo_app` is capped at 1 GB so the `memleak` fault cannot exhaust the laptop.
- Windows users run commands from WSL2 or use `docker compose` directly (Makefile targets are conveniences; every target must have a documented plain `docker compose` equivalent in the README).

## 15. DOCUMENTATION DELIVERABLES

- **README.md:** badges-free, concise: what it is, architecture picture (mermaid), quick start (3 commands), ports, fault list, how to switch LLM modes, how to run tests/eval, folder map, team credits, troubleshooting (Docker memory, port conflicts, `make reset`).
- **ARCHITECTURE.md:** component descriptions; mermaid flowchart (Section 2), sequence diagram (fault → detection → incident → RCA → UI), ER diagram (Section 6), algorithm explanations (Drain3 masking, feature vector, HST, adaptive threshold, incident state machine) with parameter tables.
- **API.md:** every endpoint and WS event with request/response examples.
- **DEMO_SCRIPT.md:** a 6–8 minute script: pre-flight checklist (start 6 minutes early so warm-up finishes), step-by-step with exact clicks, what to say, what the audience should see, fallback if something fails (switch to `cached`, use seed data), Q&A prep (why HST, why Drain3, why not LLM on every log, how are false positives handled, limits of the approach).
- **EVALUATION.md** and **ASSUMPTIONS.md** as described. `ASSUMPTIONS.md` must be pre-populated with: (1) Postgres host port 5433 to avoid local conflicts; (2) TCP sink runs inside `demo_app`; (3) `products` table created/seeded by `demo_app` and listed in the schema; (4) memory-leak capped at 500 MB and container limited to 1 GB; (5) evaluation has quick/standard/full modes with time estimates; (6) no API key needed — `mock`/`cached` modes cover everything; (7) rule-based score is combined with HST for demo reliability.

---

## 16. TESTING & VERIFICATION (must all pass before finishing)

**Unit tests (`copilot/tests/`)**
- `test_parser.py`: masking produces one template for varying ids/latencies; error template differs; HTTP fields extracted; garbage lines ignored; ISO `Z` timestamps parsed.
- `test_windower.py`: window alignment, empty windows emitted, feature values all in [0,1], bucket hashing, p95 computation, grace period.
- `test_detector.py`: warm-up learns without alerts; synthetic spike in error_rate after warm-up exceeds threshold; threshold adapts; anti-poisoning (anomalous windows not learned); reset works.
- `test_incidents.py`: open after 2 anomalous windows; merge within gap; close after quiet windows; reopen within gap; severity mapping and monotonicity; summary contents.
- `test_tools.py`: each evidence tool returns bounded output against seeded DB rows.
- `test_mock_analyzer.py`: for each of 6 synthetic evidence bundles, the correct category with confidence in the expected range.
- `test_rca_policy.py`: trigger rules, cooldown, skip status, escalation re-run limit, manual trigger.
- `test_api.py`: FastAPI TestClient for core endpoints, validation errors, pagination.
- `test_ws.py`: connect, receive hello and a published event, dead-client cleanup.
- Use a temporary Postgres (the compose `db`, reachable from the host at `localhost:5433`, via an env `TEST_DATABASE_URL`; inside Docker use `db:5432`); provide `make test` that runs inside Docker.

**Frontend:** Vitest tests for `format.ts`, severity badge, confidence ring, and the live-store reducer. `npm run build`, `npm run lint`, `tsc --noEmit` clean.

**Integration / smoke (`scripts/smoke_test.sh`)** — with the stack up and `LLM_MODE=mock`:
1. `/api/health` ok; wait for detector `ready` (script may call `seed_demo.py` or shorten warm-up via `WARMUP_WINDOWS=6` env for test).
2. Inject `bad_deploy` → assert an incident opens within 90 s with title mentioning `/checkout` and severity ≥ medium.
3. Assert RCA completes with category `bad_deployment` and confidence ≥ 0.6, with ≥ 3 evidence items and ≥ 2 distinct sources.
4. Turn fault off → assert incident resolves.
5. Repeat for `pool_exhaust`, `cpu`, `memleak`, `slow_db`, `tcp_leak` (each with the expected category).
6. Assert `/api/savings` shows `llm_calls` far smaller than `logs_processed`.
7. Frontend: `curl` the root returns HTML and `/api/health` through nginx works; a WebSocket client script receives at least one `window_score` event within 15 s.
Print a PASS/FAIL table and exit non-zero on failure.

---

## 17. BUILD ORDER (execute in this order; verify each phase; one phase per kickoff prompt — see Section 21)

1. **Scaffold & infra:** repo tree, compose, Dockerfiles, `.env.example`, Makefile, schema, DB up. *Check:* `docker compose up` starts db healthy.
2. **Demo app + loadgen + faults + changes log + `/_metrics`.** *Check:* logs appear; each fault toggles and recovers; `/ _metrics` shows the effect.
3. **Parser + collector + templates + counters.** *Check:* 5–12 stable templates after 2 min of healthy traffic (tune masking if hundreds); unit tests.
4. **Windower + detector + scores + warm-up.** *Check:* synthetic and real fault spikes cross the threshold.
5. **Incident manager + severity + summaries.** *Check:* each fault opens exactly one incident and closes after recovery; no false incident on healthy traffic over 5 min.
6. **Metrics sampler + DB stats + TCP stats + changes ingestion.**
7. **Evidence tools + mock analyzer + cached fixtures + live Anthropic loop + RCA policy + savings counters.** *Check:* all six faults classified correctly in `mock`; live mode works when key present.
8. **REST API + WebSocket + events.** *Check:* `API.md` examples run as documented.
9. **Frontend:** design system, layout, live store, then pages in this order: Overview → Incidents → Incident Detail (incl. AI card) → Demo Control (guided scenario) → Log Explorer → Templates → Evaluation → Settings → About.
10. **Evaluation harness + seed script.**
11. **Docs + smoke test + full test run + `docs/BUILD_REPORT.md`.**

---

## 18. ACCEPTANCE CRITERIA (definition of done)

- [ ] `docker compose up --build` brings up all 5 services with no manual steps; dashboard at `http://localhost:3000`, API docs at `http://localhost:8000/docs`; Postgres reachable from the host at `localhost:5433`.
- [ ] Healthy traffic for 5 minutes → **zero** false incidents after warm-up.
- [ ] Each of the 6 faults produces **one** incident within **≤ 60 s** of injection (target ≤ 40 s), severity ≥ medium, and a correct RCA (mock mode) with confidence and ≥ 3 evidence items.
- [ ] Turning a fault off resolves the incident within ~2 minutes and the detector returns to normal without restart.
- [ ] Dashboard updates live via WebSocket (no manual refresh); Reconnecting state works if the Copilot restarts.
- [ ] AI Analysis card shows live agent steps, then the full result UI described in Section 12.
- [ ] Savings card shows real numbers (e.g. thousands of logs → single-digit LLM calls) with the cost comparison.
- [ ] Guided scenario on Demo Control runs end-to-end with the real stepper.
- [ ] `make test` and `make smoke` pass; frontend build, lint, and typecheck are clean.
- [ ] `make eval` writes a report with the metrics from Section 13; Evaluation page renders it.
- [ ] Works with `LLM_MODE=live` when a valid key is present and degrades to `mock` automatically otherwise.
- [ ] All documentation files in Section 15 exist and are accurate.
- [ ] No placeholder data, no TODOs, no console errors in the browser, no unhandled exceptions in container logs during a full demo run.

---

## 19. EXPLICIT NON-GOALS (do not build)

User authentication, multi-tenant support, Kubernetes manifests, real syslog network listeners (file tailing is sufficient; mention syslog-file ingestion in docs), alert delivery to Slack/email, model fine-tuning, GPU use, cloud deployment scripts.

---

## 20. FINAL RESPONSE FORMAT (when you finish)

Reply with: (1) a short summary of what was built, (2) the exact commands to run it, (3) the verification results (test + smoke + eval output), (4) known limitations and assumptions, (5) the demo steps in 8 lines. Do not ask the user any questions.


---

## 21. PHASE KICKOFF PROMPTS (copy one at a time into the coding agent)

**Common preamble for every phase (put it first):**
> Read `INCIDENT_COPILOT_MASTER_PROMPT.md` in the repo root; it is the source of truth. Execute ONLY the phase named below. Do not start later phases. Do not rewrite earlier-phase files unless a check fails. Do not ask questions; record assumptions in `docs/ASSUMPTIONS.md`. When finished: run the phase checks, paste the real command output, list files created/changed, state anything you could not verify, then STOP and wait for me.

| # | Kickoff line to append | Sections to follow | Done when |
|---|---|---|---|
| 1 | **PHASE 1 — Scaffold & infrastructure.** Create the full repo tree (empty files allowed only where a later phase fills them, with a header comment naming the phase), Dockerfiles, `docker-compose.yml`, `.env.example`, Makefile, `.gitignore`, `schema.sql`, `docs/ASSUMPTIONS.md` (pre-populated). | 4, 5, 6, 14b | `docker compose up -d db` is healthy and `psql` shows all tables; port 5433 works from the host |
| 2 | **PHASE 2 — Demo app, load generator, faults.** | 7 | logs flow to `/logs/app.log`; each of the 6 faults turns on/off and its effect is visible in `/_metrics`; memory returns to baseline after `memleak` OFF; `tcp_leak` shows ~600 ESTABLISHED |
| 3 | **PHASE 3 — Collector, parser, Drain3, templates, counters.** Include `test_parser.py`. | 8.1, 8.2, 16 | 5–12 stable templates after 2 min healthy traffic; parser tests pass |
| 4 | **PHASE 4 — Windower, detector, scores, warm-up.** Include `test_windower.py`, `test_detector.py`. | 8.3, 8.4 | warm-up progress visible; a real injected fault pushes score above threshold; tests pass |
| 5 | **PHASE 5 — Incident manager, severity, summaries.** Include `test_incidents.py`. | 8.5 | each fault → exactly one incident, closes after recovery; 5 min healthy → zero incidents |
| 6 | **PHASE 6 — Metrics sampler, DB stats, TCP stats, changes ingestion.** | 8.6 | `metrics_samples`, `db_samples`, `changes` fill every 5 s / on fault toggle |
| 7 | **PHASE 7 — Evidence tools, mock analyzer, cached fixtures, live Anthropic loop, RCA policy, savings counters.** Include `test_tools.py`, `test_mock_analyzer.py`, `test_rca_policy.py`. | 8.7, 9 | all 6 faults classified correctly in `mock`; `cached` and `live` (if key present) work; `/api/savings` correct |
| 8 | **PHASE 8 — REST API and WebSocket.** Include `test_api.py`, `test_ws.py`, and `docs/API.md` whose examples actually run. | 10 | every endpoint and WS event works as documented |
| 9 | **PHASE 9 — Frontend dashboard.** Build in this order: design system + layout + live store → Overview → Incidents → Incident Detail (AI card) → Demo Control (guided scenario) → Log Explorer → Templates → Evaluation → Settings → About. | 11, 12 | `npm run build`, lint and `tsc --noEmit` clean; dashboard updates live; a manual bad_deploy demo works end to end in the browser |
| 10 | **PHASE 10 — Evaluation harness and seed script.** | 13 | `make eval` (quick mode) produces JSON + Markdown report and the Evaluation page renders it |
| 11 | **PHASE 11 — Final verification & documentation.** Run all tests and `scripts/smoke_test.sh`; write README, ARCHITECTURE, DEMO_SCRIPT, EVALUATION, BUILD_REPORT. | 15, 16, 18 | every box in Section 18 is checked with evidence |

**If a phase fails its check twice,** stop and report the exact error and your diagnosis instead of widening the scope.
