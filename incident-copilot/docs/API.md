# Incident Copilot — REST API & WebSocket Reference

This document provides complete documentation for the Incident Copilot REST API and WebSocket interfaces as specified in Section 10 of `INCIDENT_COPILOT_MASTER_PROMPT.md`.

---

## 1. Overview & Conventions

- **Base URL:** `http://localhost:8000` (or through reverse proxy at `/api`)
- **WebSocket URL:** `ws://localhost:8000/ws`
- **Protocol:** HTTP/1.1 with JSON payloads; WebSocket RFC 6455
- **CORS:** Enabled for all frontend origins (`allow_origins=["*"]`)
- **Timestamps:** UTC in ISO 8601 format (`YYYY-MM-DDTHH:MM:SSZ` or with microseconds/offset)

### Standard Error Response Envelope
All error responses (4xx and 5xx) follow this uniform structure:
```json
{
  "error": {
    "code": "NOT_FOUND",
    "message": "Incident 99999 not found"
  }
}
```
Standard error codes:
- `BAD_REQUEST` (400)
- `NOT_FOUND` (404)
- `CONFLICT` (409)
- `VALIDATION_ERROR` (422)
- `RATE_LIMITED` (429)
- `BAD_GATEWAY` (502)
- `SERVICE_UNAVAILABLE` (503)

---

## 2. REST Endpoints Reference

### Health & Monitoring

#### `GET /api/health` & `GET /health`
System health check reporting DB, collector, detector, and sampler status.

**Response (200 OK):**
```json
{
  "ok": true,
  "db": true,
  "collector": {
    "lines_seen": 331202,
    "last_line_ts": "2026-11-22T10:45:00.123456Z",
    "lag_seconds": 0.32,
    "parse_errors": 0,
    "running": true
  },
  "detector": {
    "state": "ready",
    "warmup_progress": 1.0,
    "windows_scored": 4151
  },
  "sampler": {
    "running": true,
    "sampling_cycles": 1240,
    "samples_collected": 1240,
    "records_persisted": 3720,
    "last_sample_ts": "2026-11-22T10:44:58.000000Z"
  },
  "llm_mode": "mock",
  "version": "1.0.0"
}
```

#### `GET /api/stats?minutes=30`
Aggregated log volume counts by level, per-minute breakdown, current anomaly score, and threshold.

**Query Parameters:**
- `minutes` (int, default=30, min=1, max=1440): Observation window in minutes.

**Response (200 OK):**
```json
{
  "minutes": 30,
  "window_seconds": 10,
  "counts_by_level": {
    "INFO": 14200,
    "WARNING": 12,
    "ERROR": 48,
    "CRITICAL": 0
  },
  "log_counts_per_minute": [
    {
      "minute": "2026-11-22T10:15:00Z",
      "total": 480,
      "by_level": {
        "INFO": 478,
        "WARNING": 0,
        "ERROR": 2,
        "CRITICAL": 0
      }
    }
  ],
  "current_score": 0.1245,
  "threshold": 0.6500,
  "logs_processed": 331202,
  "windows_scored": 4151
}
```

---

### Savings & Efficiency Counters

#### `GET /api/savings`
Real-time efficiency metrics and token cost savings comparison vs per-log naive LLM calls.

**Response (200 OK):**
```json
{
  "logs_processed": 331202,
  "llm_calls": 1,
  "windows_scored": 4151,
  "incidents_opened": 38,
  "incidents_analyzed": 1,
  "incidents_skipped": 1,
  "naive_llm_calls": 331202,
  "naive_batched_calls": 16561,
  "reduction_vs_per_log_pct": 100.0,
  "tokens_in": 1200,
  "tokens_out": 450,
  "est_cost_usd": 0.01035,
  "est_naive_cost_usd": 645.8439
}
```

---

### Anomaly Scores

#### `GET /api/scores?minutes=30`
Chronological list of 10-second window anomaly scores and feature contributions.

**Query Parameters:**
- `minutes` (int, default=30, min=1, max=1440): Time window in minutes.

**Response (200 OK):**
```json
{
  "minutes": 30,
  "scores": [
    {
      "id": 4150,
      "ts": "2026-11-22T10:44:50Z",
      "window_start": "2026-11-22T10:44:40Z",
      "window_end": "2026-11-22T10:44:50Z",
      "score": 0.1420,
      "threshold": 0.6500,
      "is_anomaly": false,
      "components": {
        "hst": 0.142,
        "error_rate": 0.0,
        "latency_p95": 0.05
      },
      "logs_count": 82,
      "error_count": 0
    }
  ]
}
```

---

### Incident Management & RCA

#### `GET /api/incidents?status=&severity=&limit=&offset=`
Paginated list of incidents with status and severity filters.

**Query Parameters:**
- `status` (string, optional): Filter by `open` or `resolved`.
- `severity` (string, optional): Filter by `low`, `medium`, `high`, or `critical`.
- `limit` (int, default=20, min=1, max=100): Results per page.
- `offset` (int, default=0, min=0): Number of results to skip.

**Response (200 OK):**
```json
{
  "total": 1,
  "limit": 20,
  "offset": 0,
  "items": [
    {
      "id": 7,
      "started_at": "2026-11-22T08:47:40Z",
      "ended_at": "2026-11-22T08:49:10Z",
      "status": "resolved",
      "severity": "high",
      "peak_score": 0.6914,
      "anomalous_windows": 3,
      "error_count": 74,
      "title": "Error spike on POST /checkout",
      "rca_status": "done",
      "rca_mode": "mock (fallback: missing ANTHROPIC_API_KEY)",
      "rca_model": "mock-rule-engine",
      "tokens_in": 0,
      "tokens_out": 0,
      "est_cost_usd": 0.0,
      "summary": {
        "signals": ["peak_score=0.6914", "errors=74"],
        "error_samples": ["NullPointer in CheckoutHandler"]
      }
    }
  ]
}
```

#### `GET /api/incidents/{id}`
Full incident details including structured summary, RCA result, and attached anomaly windows.

**Response (200 OK):**
```json
{
  "id": 7,
  "started_at": "2026-11-22T08:47:40Z",
  "ended_at": "2026-11-22T08:49:10Z",
  "status": "resolved",
  "severity": "high",
  "peak_score": 0.6914,
  "anomalous_windows": 3,
  "error_count": 74,
  "title": "Error spike on POST /checkout",
  "rca_status": "done",
  "rca_mode": "mock (fallback: missing ANTHROPIC_API_KEY)",
  "rca_model": "mock-rule-engine",
  "tokens_in": 0,
  "tokens_out": 0,
  "est_cost_usd": 0.0,
  "summary": { ... },
  "rca": {
    "root_cause": "Defective release deploy v1.4.2 introduced a NullPointerException in CheckoutHandler.",
    "category": "bad_deployment",
    "confidence": 0.85,
    "summary": "Deployment v1.4.2 released unhandled NullPointer exceptions on POST /checkout...",
    "evidence": [
      {
        "source": "changes",
        "observation": "Deployment change recorded: deploy v1.4.2 released (checkout refactor).",
        "supports": "bad_deployment"
      }
    ],
    "timeline": [
      {
        "ts": "2026-11-22T08:47:40Z",
        "event": "Incident detected with title: Error spike on POST /checkout"
      }
    ],
    "blast_radius": "POST /checkout endpoint failing for ~60% of all user checkout attempts.",
    "ruled_out": ["database_failure", "cpu_saturation"],
    "remediation": [
      {
        "priority": 1,
        "action": "Rollback deployment immediately to stable version v1.4.1",
        "command": "kubectl rollout undo deployment/shop-checkout"
      }
    ],
    "missing_information": ["Commit diff for release v1.4.2"]
  },
  "windows": [ ... ]
}
```

#### `GET /api/incidents/{id}/steps`
Retrieve the sequence of investigative tool calls and intermediate findings produced by the RCA agent.

**Response (200 OK):**
```json
[
  {
    "id": 73,
    "incident_id": 7,
    "idx": 1,
    "kind": "tool_call",
    "tool": "get_incident_overview",
    "input": { "incident_id": 7 },
    "output_summary": "",
    "ts": "2026-11-22T10:25:23Z"
  },
  {
    "id": 74,
    "incident_id": 7,
    "idx": 2,
    "kind": "tool_result",
    "tool": "get_incident_overview",
    "input": null,
    "output_summary": "{\"id\": 7, \"title\": \"Error spike on POST /checkout\"...}",
    "ts": "2026-11-22T10:25:23Z"
  }
]
```

#### `GET /api/incidents/{id}/metrics`
System, DB, and TCP metrics for the window spanning 5 minutes before incident start to incident end.

**Response (200 OK):**
```json
{
  "incident_id": 7,
  "window_start": "2026-11-22T08:42:40Z",
  "window_end": "2026-11-22T08:50:10Z",
  "demo_app": [
    {
      "ts": "2026-11-22T08:47:45Z",
      "cpu_percent": 18.2,
      "memory_rss_mb": 112.5,
      "active_threads": 10,
      "requests_per_second": 8.0,
      "p95_latency_ms": 1.0,
      "error_rate_5xx": 0.2376
    }
  ],
  "copilot_host": [ ... ],
  "db": [ ... ],
  "tcp": {
    "before": { "ESTABLISHED": 6, "TIME_WAIT": 0 },
    "during": { "ESTABLISHED": 6, "TIME_WAIT": 0 }
  }
}
```

#### `GET /api/incidents/{id}/logs?level=&limit=`
Raw logs captured during the incident's active time range.

**Response (200 OK):**
```json
{
  "incident_id": 7,
  "total": 43,
  "logs": [
    {
      "id": 14201,
      "ts": "2026-11-22T08:47:44Z",
      "level": "ERROR",
      "service": "shop",
      "message": "POST /checkout 500 1ms user=56",
      "template_id": 1,
      "method": "POST",
      "path": "/checkout",
      "status": 500,
      "latency_ms": 1
    }
  ]
}
```

#### `POST /api/incidents/{id}/analyze`
Manually trigger or re-run Root Cause Analysis on an incident (bypasses cooldown).

**Response (202 Accepted):**
```json
{
  "status": "done",
  "incident_id": 7,
  "rca": {
    "root_cause": "Defective release deploy v1.4.2 introduced a NullPointerException in CheckoutHandler.",
    "category": "bad_deployment",
    "confidence": 0.85
  }
}
```

#### `POST /api/incidents/{id}/resolve`
Manually resolve an open incident. Sets `status='resolved'`, `ended_at=now()`, and broadcasts `incident_closed`.

**Response (200 OK):**
```json
{
  "status": "resolved",
  "incident": {
    "id": 7,
    "status": "resolved",
    "ended_at": "2026-11-22T10:48:00Z"
  }
}
```

---

### Logs & Templates

#### `GET /api/logs?level=&q=&template_id=&from=&to=&limit=&offset=`
Search and filter application logs.

**Query Parameters:**
- `level` (string, optional): `INFO`, `WARNING`, `ERROR`, `CRITICAL`
- `q` (string, optional): Substring match against message
- `template_id` (int, optional): Filter by Drain3 cluster ID
- `from` (string, optional): Start timestamp (ISO 8601)
- `to` (string, optional): End timestamp (ISO 8601)
- `limit` (int, default=50, max=200): Limit results
- `offset` (int, default=0): Offset results

**Response (200 OK):**
```json
{
  "total": 331202,
  "limit": 50,
  "offset": 0,
  "items": [
    {
      "id": 331202,
      "ts": "2026-11-22T10:45:10Z",
      "level": "INFO",
      "service": "shop",
      "message": "GET /products 200 2ms user=142",
      "template_id": 2,
      "method": "GET",
      "path": "/products",
      "status": 200,
      "latency_ms": 2
    }
  ]
}
```

#### `GET /api/templates?limit=&sort=count|recent|new`
List Drain3 clusters with occurrence counts and first/last seen timestamps.

**Query Parameters:**
- `limit` (int, default=50, max=200): Maximum templates to return
- `sort` (string, default="count"): `count`, `recent`, or `new`

**Response (200 OK):**
```json
{
  "total": 8,
  "items": [
    {
      "id": 2,
      "template": "GET /products <STATUS> <MS> user=<ID>",
      "count": 248900,
      "first_seen": "2026-11-22T08:00:00Z",
      "last_seen": "2026-11-22T10:45:10Z",
      "level_hint": "INFO",
      "is_new": false
    }
  ]
}
```

---

### Metrics & Changes

#### `GET /api/metrics/latest` & `GET /metrics/latest`
Latest telemetry samples collected across application, host, and database.

**Response (200 OK):**
```json
{
  "demo_app": {
    "ts": "2026-11-22T10:45:08Z",
    "cpu_percent": 14.5,
    "memory_rss_mb": 98.4,
    "active_threads": 8,
    "requests_per_second": 8.0,
    "p95_latency_ms": 2.1,
    "error_rate_5xx": 0.0
  },
  "copilot_host": {
    "ts": "2026-11-22T10:45:08Z",
    "cpu_percent": 5.2,
    "memory_percent": 34.1,
    "load_avg_1m": 0.85
  },
  "db": {
    "ts": "2026-11-22T10:45:08Z",
    "active_connections": 3,
    "idle_in_transaction": 0,
    "waiting_locks": 0,
    "longest_query_seconds": 0.012
  }
}
```

#### `GET /api/metrics/series?minutes=30`
Time series telemetry for charts and dashboards.

**Response (200 OK):**
```json
{
  "minutes": 30,
  "demo_app": [ ... ],
  "copilot_host": [ ... ],
  "db": [ ... ]
}
```

#### `GET /api/changes?minutes=120`
Recent configuration, deployment, and operational events.

**Response (200 OK):**
```json
{
  "minutes": 120,
  "changes": [
    {
      "id": 40,
      "ts": "2026-11-22T08:48:18Z",
      "text": "rollback to v1.4.1"
    }
  ]
}
```

---

### Fault Injection Proxy

#### `GET /api/faults`
List all demo application faults and their current active states.

**Response (200 OK):**
```json
{
  "faults": [
    { "name": "cpu", "active": false, "description": "2 busy-loop threads causing high CPU utilization" },
    { "name": "memleak", "active": false, "description": "Allocates 5 MB/sec up to 500 MB (100 entries)" },
    { "name": "pool_exhaust", "active": false, "description": "Acquires all DB connections and holds them" },
    { "name": "bad_deploy", "active": false, "description": "60% 500 errors on POST /checkout due to NullPointer" },
    { "name": "slow_db", "active": false, "description": "Injects 1.5s pg_sleep into GET /products" },
    { "name": "tcp_leak", "active": false, "description": "Opens 300 sockets to sink server (~600 ESTABLISHED total)" }
  ]
}
```

#### `POST /api/faults/{name}/{state}?duration=`
Toggle a fault `on` or `off` on the demo application. Records independent `fault_events` logger line and broadcasts `fault_changed` event.

**Path Parameters:**
- `name` (string): Must be one of `cpu`, `memleak`, `pool_exhaust`, `bad_deploy`, `slow_db`, `tcp_leak`
- `state` (string): `on` or `off`

**Query Parameters:**
- `duration` (int, optional): Auto-reset duration in seconds.

**Response (200 OK):**
```json
{
  "name": "cpu",
  "active": true,
  "message": "Fault 'cpu' activated"
}
```

---

### Detector & Settings

#### `POST /api/detector/reset`
Restarts warm-up, clears model memory and baselines. Broadcasts `detector_state`.

**Response (200 OK):**
```json
{
  "status": "reset",
  "detector": {
    "state": "warming_up",
    "warmup_progress": 0.0,
    "windows_scored": 0
  }
}
```

#### `GET /api/settings`
Retrieve current runtime settings.

**Response (200 OK):**
```json
{
  "settings": {
    "min_threshold": 0.65,
    "rca_min_severity": "medium",
    "llm_mode": "mock",
    "window_seconds": 10,
    "quiet_windows": 6,
    "open_min_anomalous": 2
  }
}
```

#### `PATCH /api/settings` & `POST /api/settings`
Update runtime settings. Note: `window_seconds` is read-only.

**Request Body:**
```json
{
  "min_threshold": 0.70,
  "rca_min_severity": "high"
}
```

**Response (200 OK):**
```json
{
  "status": "updated",
  "settings": {
    "min_threshold": 0.70,
    "rca_min_severity": "high",
    "llm_mode": "mock",
    "window_seconds": 10,
    "quiet_windows": 6,
    "open_min_anomalous": 2
  }
}
```

---

### Evaluation Benchmark

#### `GET /api/evaluation/latest`
Retrieve the latest benchmark run report.

**Response (200 OK):**
```json
{
  "status": "done",
  "run_id": 1,
  "created_at": "2026-11-22T10:30:00Z",
  "report": {
    "mode": "quick",
    "detection_rate": 1.0,
    "mean_detection_delay_s": 18.5,
    "mean_time_to_rca_s": 8.2,
    "rca_accuracy": 1.0,
    "cost_reduction_pct": 99.99
  }
}
```

#### `POST /api/evaluation/run`
Trigger a background benchmark run (`quick`, `standard`, `full`). Returns 409 Conflict if an evaluation is already executing.

**Request Body:**
```json
{
  "mode": "quick"
}
```

**Response (202 Accepted):**
```json
{
  "status": "started",
  "mode": "quick",
  "message": "Evaluation benchmark started in 'quick' mode"
}
```

#### `GET /api/evaluation/status`
Check the execution state of the evaluation runner.

**Response (200 OK):**
```json
{
  "running": false,
  "mode": "quick",
  "progress": "Evaluation completed successfully",
  "latest_run_id": 1
}
```

---

## 3. WebSocket Interface (`/ws`)

### Connection Lifecycle
1. **Connect:** Client initiates WebSocket connection at `ws://localhost:8000/ws`.
2. **Hello Greeting:** Server immediately sends a `hello` event containing real-time health data.
3. **Heartbeat:** Server transmits a `ping` event every 15 seconds. If client sends `ping`, server responds with `pong`.
4. **Disconnect:** Client disconnections are safely detected; background sender tasks are cancelled and queues cleared.
5. **Backpressure Policy:** Each client has a bounded queue (capacity 100). If a client is slow and the queue fills up, the oldest event is dropped.

### Event Envelope Specification
All WebSocket events conform to:
```json
{
  "type": "<event_type>",
  "ts": "2026-11-22T10:45:00.000000Z",
  "data": { ... }
}
```

### Supported Event Types

| Event Type | Trigger Source | Sample `data` Payload |
|---|---|---|
| `hello` | On WebSocket connect | `{"ok": true, "collector": {...}, "detector": {...}, "sampler": {...}}` |
| `ping` | Server 15s heartbeat | `{}` |
| `pong` | Server response to client ping | `{}` |
| `log_rate` | Collector window log rate | `{"rate": 8.2, "lines": 82, "window_seconds": 10}` |
| `window_score` | Detector scored window | `{"score": 0.88, "threshold": 0.65, "is_anomaly": true, "components": {...}}` |
| `incident_opened` | Incident opened | `{"incident_id": 9, "title": "Error spike on POST /checkout", "severity": "high"}` |
| `incident_updated` | Severity/window update | `{"incident_id": 9, "severity": "critical", "anomalous_windows": 4}` |
| `incident_closed` | Incident resolved | `{"incident_id": 9, "status": "resolved", "duration_seconds": 90}` |
| `rca_started` | RCA investigation initiated | `{"incident_id": 9, "mode": "mock", "model": "mock-rule-engine"}` |
| `rca_step` | Live agent investigative step | `{"incident_id": 9, "idx": 1, "kind": "tool_call", "tool": "get_recent_changes"}` |
| `rca_completed` | RCA finished successfully | `{"incident_id": 9, "category": "bad_deployment", "confidence": 0.85}` |
| `rca_failed` | RCA execution error | `{"incident_id": 9, "error": "RCA failed: Timeout"}` |
| `metrics` | Sampler 5s telemetry cycle | `{"demo_app": {"cpu_percent": 12.0}, "db": {"active_connections": 2}}` |
| `change` | Detected environment change | `{"id": 41, "text": "rollback to v1.4.1", "ts": "2026-11-22T08:48:18Z"}` |
| `fault_changed` | Fault proxy activation/toggle | `{"fault": "cpu", "state": "on", "active": true, "duration": 30}` |
| `savings` | Updated counter milestone | `{"logs_processed": 331202, "llm_calls": 1, "reduction_vs_per_log_pct": 100.0}` |
| `detector_state` | Warm-up state change / reset | `{"state": "ready", "warmup_progress": 1.0, "windows_scored": 24}` |
