# Phase 7: LLM investigation client supporting mock, cached, and live Anthropic modes
from datetime import datetime, timezone
import json
import logging
import os
import time
from typing import Any, Dict, List, Optional, Tuple
import httpx

from app.agent.mock_analyzer import analyze_incident_mock, _score_evidence
from app.agent.prompts import SRE_SYSTEM_PROMPT
from app.agent.schema import RootCauseResult
from app.agent.tools import ANTHROPIC_TOOLS, TOOL_REGISTRY, execute_tool
from app.config import (
    ANTHROPIC_API_KEY,
    ANTHROPIC_MODEL,
    INPUT_TOKEN_PRICE_USD,
    OUTPUT_TOKEN_PRICE_USD,
    settings,
)
from app.db import execute, fetch_one, increment_counter
from app.events import publish

logger = logging.getLogger("copilot.agent.llm_client")

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


def record_rca_step(
    incident_id: int,
    idx: int,
    kind: str,
    tool: Optional[str] = None,
    input_data: Optional[Dict[str, Any]] = None,
    output_summary: str = "",
) -> Dict[str, Any]:
    """Persist an RCA investigation step to rca_steps and broadcast rca_step event."""
    now_ts = datetime.now(timezone.utc)
    sql = """
        INSERT INTO rca_steps (incident_id, idx, kind, tool, input, output_summary, ts)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        RETURNING id;
    """
    input_json = json.dumps(input_data) if input_data is not None else None
    summary_snippet = (output_summary[:500] if output_summary else "")

    row = fetch_one(sql, (incident_id, idx, kind, tool, input_json, summary_snippet, now_ts))
    step_id = row[0] if row else idx

    step_envelope = {
        "id": step_id,
        "incident_id": incident_id,
        "idx": idx,
        "kind": kind,
        "tool": tool,
        "input": input_data,
        "output_summary": summary_snippet,
        "ts": now_ts.isoformat(),
    }
    publish("rca_step", step_envelope)
    return step_envelope


def _save_incident_rca_result(
    incident_id: int,
    result: RootCauseResult,
    mode: str,
    model: str,
    started_at: datetime,
    finished_at: datetime,
    tokens_in: int = 0,
    tokens_out: int = 0,
    latency_ms: int = 0,
):
    """Save finalized RCA result and cost accounting into incidents and llm_usage."""
    result.apply_confidence_rules()
    res_dict = result.model_dump()

    est_cost = round(
        (tokens_in * INPUT_TOKEN_PRICE_USD) + (tokens_out * OUTPUT_TOKEN_PRICE_USD),
        5,
    )

    update_sql = """
        UPDATE incidents
        SET rca_status = 'done',
            rca = %s,
            rca_started_at = %s,
            rca_finished_at = %s,
            rca_model = %s,
            rca_mode = %s,
            tokens_in = %s,
            tokens_out = %s,
            est_cost_usd = %s
        WHERE id = %s;
    """
    execute(
        update_sql,
        (
            json.dumps(res_dict),
            started_at,
            finished_at,
            model,
            mode,
            tokens_in,
            tokens_out,
            est_cost,
            incident_id,
        ),
    )

    # Insert usage accounting row
    usage_sql = """
        INSERT INTO llm_usage (
            ts, incident_id, mode, model, tokens_in, tokens_out, est_cost_usd, latency_ms
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s);
    """
    execute(
        usage_sql,
        (
            finished_at,
            incident_id,
            mode,
            model,
            tokens_in,
            tokens_out,
            est_cost,
            latency_ms,
        ),
    )

    # Only count actual LLM calls (live Anthropic or cached fixture calls), never mock or fallback runs
    if mode in ("live", "cached"):
        increment_counter("llm_calls", 1)

    publish(
        "rca_completed",
        {
            "incident_id": incident_id,
            "status": "done",
            "mode": mode,
            "model": model,
            "rca": res_dict,
            "est_cost_usd": est_cost,
        },
    )


def run_mock_investigation(incident_id: int, mode_label: str = "mock") -> RootCauseResult:
    """Run deterministic mock investigation, logging simulated tool steps."""
    started_at = datetime.now(timezone.utc)
    t0 = time.time()

    publish("rca_started", {"incident_id": incident_id, "mode": mode_label})

    # Step 1: Incident overview
    record_rca_step(incident_id, 1, "tool_call", "get_incident_overview", {"incident_id": incident_id})
    res1 = execute_tool("get_incident_overview", {"incident_id": incident_id}, incident_id)
    record_rca_step(incident_id, 2, "tool_result", "get_incident_overview", None, res1)

    # Step 2: Recent changes
    record_rca_step(incident_id, 3, "tool_call", "get_recent_changes", {"incident_id": incident_id, "minutes_before": 60})
    res2 = execute_tool("get_recent_changes", {"incident_id": incident_id, "minutes_before": 60}, incident_id)
    record_rca_step(incident_id, 4, "tool_result", "get_recent_changes", None, res2)

    # Step 3: Endpoint health
    record_rca_step(incident_id, 5, "tool_call", "get_endpoint_health", {"incident_id": incident_id})
    res3 = execute_tool("get_endpoint_health", {"incident_id": incident_id}, incident_id)
    record_rca_step(incident_id, 6, "tool_result", "get_endpoint_health", None, res3)

    # Step 4: System and DB metrics
    record_rca_step(incident_id, 7, "tool_call", "get_system_metrics", {"incident_id": incident_id})
    res4 = execute_tool("get_system_metrics", {"incident_id": incident_id}, incident_id)
    record_rca_step(incident_id, 8, "tool_result", "get_system_metrics", None, res4)

    # Analyze real evidence
    result = analyze_incident_mock(incident_id)

    # Final step
    record_rca_step(
        incident_id,
        9,
        "final",
        "submit_root_cause",
        result.model_dump(),
        f"Concluded RCA: {result.category} (confidence={result.confidence})",
    )

    finished_at = datetime.now(timezone.utc)
    latency_ms = int((time.time() - t0) * 1000)

    _save_incident_rca_result(
        incident_id=incident_id,
        result=result,
        mode=mode_label,
        model="mock-rule-engine",
        started_at=started_at,
        finished_at=finished_at,
        tokens_in=0,
        tokens_out=0,
        latency_ms=latency_ms,
    )
    return result


def run_cached_investigation(incident_id: int) -> RootCauseResult:
    """Execute evidence tools for real, identify matching signature, and return validated fixture."""
    started_at = datetime.now(timezone.utc)
    t0 = time.time()

    publish("rca_started", {"incident_id": incident_id, "mode": "cached"})

    # Step 1: Overview
    record_rca_step(incident_id, 1, "tool_call", "get_incident_overview", {"incident_id": incident_id})
    res1 = execute_tool("get_incident_overview", {"incident_id": incident_id}, incident_id)
    record_rca_step(incident_id, 2, "tool_result", "get_incident_overview", None, res1)

    # Step 2: Changes
    record_rca_step(incident_id, 3, "tool_call", "get_recent_changes", {"incident_id": incident_id, "minutes_before": 60})
    res2 = execute_tool("get_recent_changes", {"incident_id": incident_id, "minutes_before": 60}, incident_id)
    record_rca_step(incident_id, 4, "tool_result", "get_recent_changes", None, res2)

    # Step 3: Endpoints
    record_rca_step(incident_id, 5, "tool_call", "get_endpoint_health", {"incident_id": incident_id})
    res3 = execute_tool("get_endpoint_health", {"incident_id": incident_id}, incident_id)
    record_rca_step(incident_id, 6, "tool_result", "get_endpoint_health", None, res3)

    # Step 4: DB stats
    record_rca_step(incident_id, 7, "tool_call", "get_db_stats", {"incident_id": incident_id})
    res4 = execute_tool("get_db_stats", {"incident_id": incident_id}, incident_id)
    record_rca_step(incident_id, 8, "tool_result", "get_db_stats", None, res4)

    # Real analysis to determine category
    mock_res = analyze_incident_mock(incident_id)
    category = mock_res.category

    # Map category to fixture filename
    fixture_map = {
        "bad_deployment": "bad_deploy.json",
        "cpu_saturation": "cpu.json",
        "memory_leak": "memleak.json",
        "db_connection_pool_exhaustion": "pool_exhaust.json",
        "slow_database": "slow_db.json",
        "network_tcp_leak": "tcp_leak.json",
    }
    fixture_filename = fixture_map.get(category, "bad_deploy.json")
    fixture_path = os.path.join(FIXTURES_DIR, fixture_filename)

    if os.path.exists(fixture_path):
        with open(fixture_path, "r", encoding="utf-8") as f:
            fixture_data = json.load(f)
        result = RootCauseResult(**fixture_data)
    else:
        result = mock_res

    # Final step
    record_rca_step(
        incident_id,
        9,
        "final",
        "submit_root_cause",
        result.model_dump(),
        f"Concluded Cached RCA: {result.category} (confidence={result.confidence})",
    )

    finished_at = datetime.now(timezone.utc)
    latency_ms = int((time.time() - t0) * 1000)

    _save_incident_rca_result(
        incident_id=incident_id,
        result=result,
        mode="cached",
        model="cached-fixture",
        started_at=started_at,
        finished_at=finished_at,
        tokens_in=1200,
        tokens_out=450,
        latency_ms=latency_ms,
    )
    return result


def run_live_investigation(incident_id: int) -> RootCauseResult:
    """Run real Anthropic tool-calling loop (or fallback to mock if key missing)."""
    api_key = settings.anthropic_api_key if hasattr(settings, "anthropic_api_key") else ANTHROPIC_API_KEY
    if not api_key:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "")

    if not api_key:
        logger.warning("ANTHROPIC_API_KEY not configured. Falling back to mock RCA mode.")
        return run_mock_investigation(incident_id, mode_label="mock (fallback: missing ANTHROPIC_API_KEY)")

    started_at = datetime.now(timezone.utc)
    t0 = time.time()
    model = settings.model or ANTHROPIC_MODEL

    publish("rca_started", {"incident_id": incident_id, "mode": "live", "model": model})

    messages: List[Dict[str, Any]] = [
        {
            "role": "user",
            "content": (
                f"An anomaly incident #{incident_id} has occurred. "
                "Please investigate the incident using your evidence tools to determine the root cause, "
                "timeline, blast radius, ruled-out causes, and remediation checklist. "
                "Conclude by calling the submit_root_cause tool."
            ),
        }
    ]

    total_tokens_in = 0
    total_tokens_out = 0
    step_idx = 1
    final_result: Optional[RootCauseResult] = None
    repair_retries = 0

    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
    }

    # Tool calling loop: max 8 turns
    for turn in range(8):
        body = {
            "model": model,
            "max_tokens": 1500,
            "temperature": 0.0,
            "system": SRE_SYSTEM_PROMPT,
            "tools": ANTHROPIC_TOOLS,
            "messages": messages,
        }

        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(url, headers=headers, json=body)

            if resp.status_code != 200:
                logger.error("Anthropic API error HTTP %d: %s", resp.status_code, resp.text[:200])
                break

            data = resp.json()
            usage = data.get("usage", {})
            total_tokens_in += usage.get("input_tokens", 0)
            total_tokens_out += usage.get("output_tokens", 0)

            content_blocks = data.get("content", [])
            assistant_content = []
            tool_calls = []

            for block in content_blocks:
                assistant_content.append(block)
                if block.get("type") == "tool_use":
                    tool_calls.append(block)

            messages.append({"role": "assistant", "content": assistant_content})

            if not tool_calls:
                break

            tool_results_content = []
            submitted = False

            for tc in tool_calls:
                t_id = tc["id"]
                t_name = tc["name"]
                t_input = tc.get("input", {})

                # Record tool call step
                record_rca_step(
                    incident_id,
                    step_idx,
                    "tool_call",
                    t_name,
                    t_input,
                    f"Calling {t_name}",
                )
                step_idx += 1

                if t_name == "submit_root_cause":
                    try:
                        final_result = RootCauseResult(**t_input)
                        final_result.apply_confidence_rules()
                        t_output = "Root cause submission accepted and validated."
                        submitted = True
                    except Exception as ve:
                        if repair_retries < 1:
                            repair_retries += 1
                            t_output = f"Validation Error in schema: {ve}. Please correct the fields and call submit_root_cause again."
                        else:
                            t_output = f"Fatal Validation Error: {ve}. Terminating."
                            submitted = True
                else:
                    t_output = execute_tool(t_name, t_input, default_incident_id=incident_id)

                # Record tool result step
                record_rca_step(
                    incident_id,
                    step_idx,
                    "tool_result",
                    t_name,
                    None,
                    t_output,
                )
                step_idx += 1

                tool_results_content.append({
                    "type": "tool_result",
                    "tool_use_id": t_id,
                    "content": t_output,
                })

            messages.append({"role": "user", "content": tool_results_content})

            if submitted and final_result is not None:
                break

        except Exception as e:
            logger.error("Error in live Anthropic iteration: %s", e)
            break

    finished_at = datetime.now(timezone.utc)
    latency_ms = int((time.time() - t0) * 1000)

    if final_result:
        _save_incident_rca_result(
            incident_id=incident_id,
            result=final_result,
            mode="live",
            model=model,
            started_at=started_at,
            finished_at=finished_at,
            tokens_in=total_tokens_in,
            tokens_out=total_tokens_out,
            latency_ms=latency_ms,
        )
        return final_result
    else:
        # Fallback to mock on loop failure
        logger.warning("Live loop did not produce valid RCA; falling back to mock analyzer.")
        return run_mock_investigation(incident_id, mode_label="mock (fallback: live incomplete)")


def run_rca(incident_id: int) -> RootCauseResult:
    """Entry point for running RCA based on current LLM_MODE setting."""
    mode = (settings.llm_mode or "mock").lower()

    if mode == "live":
        return run_live_investigation(incident_id)
    elif mode == "cached":
        return run_cached_investigation(incident_id)
    else:
        return run_mock_investigation(incident_id, mode_label="mock")
