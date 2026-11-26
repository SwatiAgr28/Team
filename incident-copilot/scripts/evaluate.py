#!/usr/bin/env python3
"""scripts/evaluate.py — Automated Benchmark Evaluation CLI for Incident Copilot.

Follows Section 13 of INCIDENT_COPILOT_MASTER_PROMPT.md.
Evaluates detection latency, false alarms, RCA precision, keyword accuracy,
and compares against traditional static 5xx threshold alerting.

Usage:
  python scripts/evaluate.py --mode quick
  python scripts/evaluate.py --mode standard
  python scripts/evaluate.py --mode full
  python scripts/evaluate.py --mode quick --runs 1 --observe-min 0.5 --recovery-wait 30 --faults bad_deploy,slow_db
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

# Ensure copilot package is importable whether run from host or inside container
REPO_ROOT = Path(__file__).resolve().parent.parent
COPILOT_DIR = REPO_ROOT / "copilot"

if str(COPILOT_DIR) not in sys.path:
    sys.path.insert(0, str(COPILOT_DIR))
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Also support running inside /app in docker
if "/app" not in sys.path and Path("/app/app").exists():
    sys.path.insert(0, "/app")

from app.eval.harness import (
    ALL_FAULTS,
    EvaluationConfig,
    EvaluationHarness,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Incident Copilot Benchmark Evaluation Runner (Section 13)"
    )
    parser.add_argument(
        "--mode",
        choices=["quick", "standard", "full"],
        default="quick",
        help="Evaluation mode: quick (default, 6x1), standard (6x2), full (6x3)",
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=None,
        help="Override repetitions per fault",
    )
    parser.add_argument(
        "--observe-min",
        type=float,
        default=None,
        help="Override healthy baseline observation duration in minutes",
    )
    parser.add_argument(
        "--faults",
        type=str,
        default=None,
        help="Comma-separated subset of faults (e.g. 'cpu,bad_deploy,slow_db')",
    )
    parser.add_argument(
        "--recovery-wait",
        type=float,
        default=None,
        help="Override quiet recovery wait between faults in seconds",
    )
    parser.add_argument(
        "--timeout-detection",
        type=float,
        default=180.0,
        help="Maximum seconds to wait for incident detection (default: 180s)",
    )
    parser.add_argument(
        "--timeout-rca",
        type=float,
        default=120.0,
        help="Maximum seconds to wait for RCA completion (default: 120s)",
    )
    parser.add_argument(
        "--api-url",
        type=str,
        default=None,
        help="Incident Copilot API base URL (default: auto-detected)",
    )
    parser.add_argument(
        "--demo-url",
        type=str,
        default=None,
        help="Demo application base URL (default: auto-detected)",
    )
    parser.add_argument(
        "--db-url",
        type=str,
        default=None,
        help="PostgreSQL connection URL (default: auto-detected)",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default=None,
        help="Directory to save report artifacts (default: results)",
    )
    return parser.parse_args()


def detect_endpoints(args: argparse.Namespace) -> tuple[str, str, str]:
    """Detect appropriate URLs for host or container environment."""
    # API URL
    api_url = args.api_url or os.environ.get("COPILOT_API_URL")
    if not api_url:
        if Path("/app").exists() and os.environ.get("HOSTNAME"):
            api_url = "http://localhost:8000"
        else:
            api_url = "http://localhost:8000"

    # Demo URL
    demo_url = args.demo_url or os.environ.get("DEMO_APP_URL")
    if not demo_url:
        if Path("/app").exists() and os.environ.get("HOSTNAME"):
            demo_url = "http://demo_app:8001"
        else:
            demo_url = "http://localhost:8001"

    # DB URL
    db_url = args.db_url or os.environ.get("DATABASE_URL")
    if not db_url:
        if Path("/app").exists() and os.environ.get("HOSTNAME"):
            db_url = "postgresql://copilot:copilot@db:5432/copilot"
        else:
            db_url = "postgresql://copilot:copilot@localhost:5433/copilot"

    return api_url, demo_url, db_url


def print_cli_summary(report: dict):
    """Print clean formatted summary table to console."""
    print("\n" + "=" * 78)
    print("           INCIDENT COPILOT — BENCHMARK EVALUATION RESULTS")
    print("=" * 78)
    print(f" Mode:                   {report.get('mode', '').upper()}")
    print(f" Timestamp:              {report.get('timestamp')}")
    print(f" Healthy Observation:    {report.get('observe_minutes')} min")
    print(f" False Alarms / Hour:    {report.get('false_alarms_per_hour', 0.0):.2f}/h")
    print("-" * 78)
    print(" AGGREGATE PERFORMANCE:")
    print(f"   Detection Rate:       {report.get('detection_rate', 0.0)*100:.1f}% ({report.get('detected_runs')}/{report.get('total_runs')} runs)")
    print(f"   Mean Detection Delay: {report.get('mean_detection_delay_s', 0.0):.1f} s (median: {report.get('median_detection_delay_s', 0.0):.1f}s, p95: {report.get('p95_detection_delay_s', 0.0):.1f}s)")
    print(f"   Mean Time to RCA:     {report.get('mean_time_to_rca_s', 0.0):.1f} s")
    print(f"   RCA Category Match:   {report.get('rca_accuracy', 0.0)*100:.1f}%")
    print(f"   Keyword Hit Rate:     {report.get('keyword_accuracy', 0.0)*100:.1f}%")
    calls_made = report.get('llm_calls_made', 0)
    calls_naive = report.get('llm_calls_naive', 0)
    cost_actual = float(report.get('est_cost_usd', 0.0))
    cost_naive = float(report.get('est_naive_cost_usd', 0.0))
    call_red_str = f"~{(1.0 - calls_made/calls_naive)*100.0:.6f}%" if calls_naive > 0 else f"{report.get('call_reduction_pct', 0.0):.2f}%"
    cost_red_str = f"~{(1.0 - cost_actual/cost_naive)*100.0:.6f}%" if cost_naive > 0 else f"{report.get('cost_reduction_pct', 0.0):.2f}%"
    cost_str = f"${cost_actual:.5f}" if cost_actual > 0 else "$0.00"
    print(f"   LLM Calls / Naive:    {calls_made} / {calls_naive} ({call_red_str} call reduction)")
    print(f"   Cost Reduction:       {cost_red_str} ({cost_str} vs ${cost_naive:.2f} naive)")
    static_comp = report.get("static_baseline_comparison", {})
    print("-" * 78)
    print(" STATIC 5XX ALERT COMPARISON (5xx > 10% over 30s):")
    print(f"   Alerts Generated:     {static_comp.get('alerts_generated', 0)} / {report.get('total_runs', 0)} runs ({static_comp.get('static_rule_detection_rate', 0.0)*100:.1f}%)")
    print(f"   True Positives:       {static_comp.get('true_positives', 0)}")
    print(f"   False Positives:      {static_comp.get('false_positives', 0)}")
    print(f"   Missed Incidents:     {static_comp.get('missed_incidents', 0)} ({', '.join(static_comp.get('static_rule_missed_faults', []))})")
    print(f"   Mean Alert Delay:     {static_comp.get('mean_detection_delay_static_s', 30.0):.1f} s")
    print("-" * 78)
    print(" FAULT BREAKDOWN:")
    print(f" {'Fault':<14} {'Detected':<10} {'Delay':<10} {'RCA Category':<30} {'Match':<8} {'Keyword':<8}")
    print(" " + "-" * 76)
    for fr in report.get("fault_results", []):
        det_str = "YES" if fr.get("detected") else "NO"
        delay_str = f"{fr.get('delay_s'):.1f}s" if fr.get("delay_s") is not None else "N/A"
        cat_str = (fr.get("category") or "N/A")[:28]
        match_str = "PASS" if fr.get("rca_correct") else "FAIL"
        kw_str = "PASS" if fr.get("keyword_hit") else "FAIL"
        print(f" {fr.get('fault'):<14} {det_str:<10} {delay_str:<10} {cat_str:<30} {match_str:<8} {kw_str:<8}")
    print("=" * 78 + "\n")


def main():
    args = parse_args()
    api_url, demo_url, db_url = detect_endpoints(args)

    faults_list = None
    if args.faults:
        if args.faults.strip().lower() in ("all", "*"):
            faults_list = list(ALL_FAULTS)
        else:
            faults_list = [f.strip() for f in args.faults.split(",") if f.strip()]

    # Output directory resolution
    output_dir = args.output_dir
    if not output_dir:
        if Path("/app/results").exists() or Path("/app").exists():
            output_dir = "/app/results"
        else:
            output_dir = str(REPO_ROOT / "results")

    config = EvaluationConfig.from_mode(
        mode=args.mode,
        runs=args.runs,
        observe_min=args.observe_min,
        faults=faults_list,
        recovery_wait=args.recovery_wait,
        timeout_detection=args.timeout_detection,
        timeout_rca=args.timeout_rca,
        api_url=api_url,
        demo_url=demo_url,
        db_url=db_url,
        output_dir=output_dir,
    )

    print(f"Incident Copilot Evaluation Benchmark — Mode: {config.mode.upper()}")
    print(f"Target API:   {config.api_url}")
    print(f"Target Demo:  {config.demo_url}")
    print(f"Faults ({len(config.faults)}): {', '.join(config.faults)}")
    print(f"Repetitions:  {config.runs} run(s) per fault")
    print(f"Observation:  {config.observe_min:.1f} min")
    print(f"Output Dir:   {config.output_dir}\n")

    def progress_print(msg: str):
        now_str = datetime.now().strftime("%H:%M:%S")
        print(f"[{now_str}] {msg}", flush=True)

    harness = EvaluationHarness(config, progress_callback=progress_print)
    try:
        report = harness.run()
        print_cli_summary(report)
        return 0
    except KeyboardInterrupt:
        print("\nEvaluation interrupted by user.")
        for f in config.faults:
            try:
                harness.stop_fault(f)
            except Exception:
                pass
        return 130
    except Exception as e:
        print(f"\nEvaluation failed with error: {e}", file=sys.stderr)
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
