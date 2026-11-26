"""copilot/tests/test_evaluation.py — Unit tests for Phase 10 Evaluation Harness and Seed Script.

Tests statistical computations, percentile calculations, ground truth mappings,
keyword validation, static baseline comparisons, Markdown/JSON report generators,
fault cleanup guarantees, and seed script idempotency.
"""

from datetime import datetime, timezone
import json
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest

from app.eval.harness import (
    ALL_FAULTS,
    GROUND_TRUTH,
    GROUND_TRUTH_KEYWORDS,
    EvaluationConfig,
    EvaluationHarness,
    compute_percentile,
)


def test_ground_truth_mappings():
    """Verify all 6 faults map to the exact canonical ground truth categories."""
    expected = {
        "cpu": "cpu_saturation",
        "memleak": "memory_leak",
        "pool_exhaust": "db_connection_pool_exhaustion",
        "bad_deploy": "bad_deployment",
        "slow_db": "slow_database",
        "tcp_leak": "network_tcp_leak",
    }
    for fault, category in expected.items():
        assert fault in GROUND_TRUTH
        assert GROUND_TRUTH[fault] == category

    # Check keywords exist and have at least 4 keywords each
    for fault in ALL_FAULTS:
        assert fault in GROUND_TRUTH_KEYWORDS
        assert len(GROUND_TRUTH_KEYWORDS[fault]) >= 4


def test_compute_percentile():
    """Verify linear percentile interpolation math."""
    assert compute_percentile([], 95.0) == 0.0
    assert compute_percentile([10.0], 95.0) == 10.0
    assert compute_percentile([10.0, 20.0], 50.0) == 15.0

    # 10 values from 1 to 10
    vals = [float(i) for i in range(1, 11)]
    # 50th percentile of 1..10 is 5.5
    assert compute_percentile(vals, 50.0) == 5.5
    # 95th percentile
    p95 = compute_percentile(vals, 95.0)
    assert 9.0 <= p95 <= 10.0


def test_config_modes_and_overrides():
    """Test configuration presets and parameter overrides."""
    q = EvaluationConfig.from_mode("quick")
    assert q.mode == "quick"
    assert q.runs == 1
    assert q.observe_min == 1.0
    assert q.recovery_wait == 90.0

    s = EvaluationConfig.from_mode("standard")
    assert s.mode == "standard"
    assert s.runs == 2
    assert s.observe_min == 3.0
    assert s.recovery_wait == 120.0

    f = EvaluationConfig.from_mode("full")
    assert f.mode == "full"
    assert f.runs == 3
    assert f.observe_min == 5.0
    assert f.recovery_wait == 180.0

    # Overrides
    custom = EvaluationConfig.from_mode(
        "quick",
        runs=5,
        observe_min=0.2,
        recovery_wait=10.0,
        faults=["cpu", "bad_deploy"],
    )
    assert custom.runs == 5
    assert custom.observe_min == 0.2
    assert custom.recovery_wait == 10.0
    assert custom.faults == ["cpu", "bad_deploy"]


def test_compute_aggregates():
    """Test calculation of statistical distributions and aggregate KPIs."""
    config = EvaluationConfig(mode="quick", runs=1, observe_min=1.0)
    harness = EvaluationHarness(config)

    fault_results = [
        {
            "fault": "cpu",
            "detected": True,
            "delay_s": 15.0,
            "incident_id": 1,
            "time_to_rca_s": 6.0,
            "category": "cpu_saturation",
            "expected_category": "cpu_saturation",
            "rca_correct": True,
            "keyword_hit": True,
            "static_baseline_fired": False,
            "static_baseline_delay_s": None,
        },
        {
            "fault": "bad_deploy",
            "detected": True,
            "delay_s": 18.0,
            "incident_id": 2,
            "time_to_rca_s": 8.0,
            "category": "bad_deployment",
            "expected_category": "bad_deployment",
            "rca_correct": True,
            "keyword_hit": True,
            "static_baseline_fired": True,
            "static_baseline_delay_s": 30.0,
        },
        {
            "fault": "slow_db",
            "detected": True,
            "delay_s": 21.0,
            "incident_id": 3,
            "time_to_rca_s": 10.0,
            "category": "slow_database",
            "expected_category": "slow_database",
            "rca_correct": True,
            "keyword_hit": True,
            "static_baseline_fired": False,
            "static_baseline_delay_s": None,
        },
    ]

    baseline_stats = {
        "observe_minutes": 1.0,
        "false_alarms_count": 0,
        "false_alarms_per_hour": 0.0,
    }
    savings_stats = {
        "logs_processed": 5000,
        "llm_calls": 3,
        "cost_reduction_pct": 99.94,
    }

    report = harness.compute_aggregates(fault_results, baseline_stats, savings_stats)

    assert report["mode"] == "quick"
    assert report["detection_rate"] == 1.0
    assert report["detected_runs"] == 3
    assert report["total_runs"] == 3
    assert report["mean_detection_delay_s"] == 18.0
    assert report["median_detection_delay_s"] == 18.0
    assert report["mean_time_to_rca_s"] == 8.0
    assert report["rca_accuracy"] == 1.0
    assert report["keyword_accuracy"] == 1.0
    assert report["false_alarms_per_hour"] == 0.0
    assert report["cost_reduction_pct"] == 99.94
    assert report["static_baseline_comparison"]["static_rule_detection_rate"] == pytest.approx(0.3333, abs=0.01)


def test_markdown_report_formatting(tmp_path):
    """Test generating GitHub Flavored Markdown report."""
    config = EvaluationConfig(mode="quick", output_dir=str(tmp_path))
    harness = EvaluationHarness(config)

    dummy_report = {
        "mode": "quick",
        "timestamp": "2026-11-22T18:00:00Z",
        "status": "completed",
        "observe_minutes": 1.0,
        "false_alarms_per_hour": 0.0,
        "detection_rate": 1.0,
        "mean_detection_delay_s": 17.5,
        "median_detection_delay_s": 16.0,
        "p95_detection_delay_s": 22.0,
        "mean_time_to_rca_s": 7.5,
        "rca_accuracy": 1.0,
        "keyword_accuracy": 1.0,
        "llm_calls_made": 6,
        "llm_calls_naive": 12000,
        "cost_reduction_pct": 99.95,
        "fault_results": [
            {
                "fault": "bad_deploy",
                "detected": True,
                "delay_s": 14.5,
                "category": "bad_deployment",
                "expected_category": "bad_deployment",
                "rca_correct": True,
                "keyword_hit": True,
                "static_baseline_fired": True,
            }
        ],
    }

    md = harness.generate_markdown_report(dummy_report)
    assert "# Incident Copilot — Benchmark Evaluation Report" in md
    assert "100.0%" in md
    assert "17.5 s" in md
    assert "`bad_deploy`" in md
    assert "bad_deployment" in md


def test_fault_cleanup_guaranteed(tmp_path):
    """Verify that execute_fault_run ALWAYS turns fault OFF even on error."""
    config = EvaluationConfig(
        mode="quick",
        output_dir=str(tmp_path),
        recovery_wait=0.01,
        timeout_detection=0.05,
        timeout_rca=0.05,
    )
    harness = EvaluationHarness(config)

    turned_off = []

    def mock_post(path, payload=None, timeout=10.0):
        if "/api/faults/" in path and "/off" in path:
            turned_off.append(path)
            return {"status": "ok"}
        if "/api/faults/" in path and "/on" in path:
            return {"status": "ok"}
        raise RuntimeError("Simulated network timeout during detection")

    def mock_get(path, timeout=10.0):
        if path == "/api/faults":
            return {"faults": [{"name": "bad_deploy", "active": False}]}
        return {}

    with patch.object(harness, "_http_post", side_effect=mock_post), \
         patch.object(harness, "_http_get", side_effect=mock_get):
        res = harness.execute_fault_run("bad_deploy", 1, 1)

    assert res["detected"] is False
    assert len(turned_off) >= 1
    assert any("bad_deploy/off" in p for p in turned_off)


def test_checkpointing_saves_and_preserves_on_interrupt(tmp_path):
    """Verify that checkpointing saves progress without corrupting and preserves data on interrupt."""
    config = EvaluationConfig(
        mode="quick",
        output_dir=str(tmp_path),
        recovery_wait=0.01,
        timeout_detection=0.05,
        timeout_rca=0.05,
    )
    harness = EvaluationHarness(config)

    fault_results = [
        {
            "fault": "cpu",
            "detected": True,
            "delay_s": 15.0,
            "incident_id": 1,
            "time_to_rca_s": 6.0,
            "category": "cpu_saturation",
            "expected_category": "cpu_saturation",
            "rca_correct": True,
            "keyword_hit": True,
            "static_baseline_fired": False,
            "static_baseline_delay_s": None,
        }
    ]
    baseline_stats = {"observe_minutes": 1.0, "false_alarms_count": 0, "false_alarms_per_hour": 0.0}

    # Save regular checkpoint
    harness._save_checkpoint(fault_results, baseline_stats, completed_runs=1, total_runs=6, interrupted=False)

    ckpt_json = tmp_path / "eval_checkpoint.json"
    ckpt_md = tmp_path / "eval_checkpoint.md"
    assert ckpt_json.exists()
    assert ckpt_md.exists()

    with open(ckpt_json, "r") as f:
        data = json.load(f)
    assert data["status"] == "in_progress (1/6)"
    assert data["detection_rate"] == 1.0
    assert len(data["fault_results"]) == 1

    # Save interrupted checkpoint
    harness._save_checkpoint(fault_results, baseline_stats, completed_runs=1, total_runs=6, interrupted=True)
    with open(ckpt_json, "r") as f:
        data_interrupted = json.load(f)
    assert data_interrupted["status"] == "interrupted (1/6)"
    assert data_interrupted["fault_results"][0]["fault"] == "cpu"
