# Phase 8 & 10: Benchmark evaluation runner endpoints: run, status, latest
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException

from app.api.schemas import (
    EvalLatestResponse,
    EvalRunRequest,
    EvalRunStartResponse,
    EvalStatusResponse,
)
from app.db import execute, fetch_one
from app.eval.harness import EvaluationConfig, EvaluationHarness

logger = logging.getLogger("copilot.api.eval")

router = APIRouter(prefix="/evaluation", tags=["evaluation"])


class EvalManager:
    """Manages background benchmark evaluation tasks and runs."""

    def __init__(self):
        self._lock = threading.Lock()
        self.running: bool = False
        self.mode: Optional[str] = None
        self.progress: Optional[str] = None
        self.latest_run_id: Optional[int] = None
        self.started_at: Optional[float] = None

    def start_eval(self, mode: str):
        with self._lock:
            if self.running:
                raise HTTPException(
                    status_code=409,
                    detail="An evaluation benchmark is already running",
                )
            self.running = True
            self.mode = mode
            self.progress = f"Initializing {mode} evaluation..."
            self.started_at = time.time()

        th = threading.Thread(
            target=self._run_eval_worker,
            args=(mode,),
            daemon=True,
            name=f"eval-worker-{mode}",
        )
        th.start()

    def _run_eval_worker(self, mode: str):
        try:
            logger.info("Starting background evaluation benchmark in mode: %s", mode)
            self.progress = f"Initializing {mode} evaluation harness..."

            def _on_progress(msg: str):
                self.progress = msg

            output_dir = "/app/results" if Path("/app/results").exists() else "results"
            config = EvaluationConfig.from_mode(
                mode=mode,
                api_url="http://localhost:8000",
                output_dir=output_dir,
            )
            harness = EvaluationHarness(config, progress_callback=_on_progress)
            report = harness.run()

            # Retrieve persisted latest run ID
            row = fetch_one("SELECT id FROM eval_runs ORDER BY id DESC LIMIT 1;")
            if row:
                self.latest_run_id = int(row[0])

            self.progress = "Evaluation completed successfully"
            logger.info("Evaluation benchmark completed. Run ID: %s", self.latest_run_id)

        except Exception as e:
            logger.error("Evaluation run failed: %s", e)
            self.progress = f"Evaluation failed: {e}"
        finally:
            with self._lock:
                self.running = False


eval_manager = EvalManager()


@router.get("/status", response_model=EvalStatusResponse)
async def get_eval_status():
    """Retrieve the current running state and progress of the evaluation harness."""
    # Check latest run ID from DB if not cached
    latest_id = eval_manager.latest_run_id
    if latest_id is None:
        row = fetch_one("SELECT id FROM eval_runs ORDER BY id DESC LIMIT 1;")
        if row:
            latest_id = int(row[0])

    return EvalStatusResponse(
        running=eval_manager.running,
        mode=eval_manager.mode,
        progress=eval_manager.progress,
        latest_run_id=latest_id,
    )


@router.post("/run", status_code=202, response_model=EvalRunStartResponse)
async def start_evaluation(payload: EvalRunRequest):
    """Start an evaluation benchmark run in the background (quick, standard, or full)."""
    eval_manager.start_eval(payload.mode)
    return EvalRunStartResponse(
        status="started",
        mode=payload.mode,
        message=f"Evaluation benchmark started in '{payload.mode}' mode",
    )


@router.get("/latest", response_model=EvalLatestResponse)
async def get_latest_evaluation():
    """Retrieve the most recent benchmark evaluation report."""
    row = fetch_one("SELECT id, created_at, report FROM eval_runs ORDER BY id DESC LIMIT 1;")
    if not row:
        return EvalLatestResponse(status="none", run_id=None, created_at=None, report=None)

    rep = row[2]
    if isinstance(rep, str):
        try:
            rep = json.loads(rep)
        except Exception:
            pass

    return EvalLatestResponse(
        status="done",
        run_id=int(row[0]),
        created_at=row[1].isoformat() if row[1] else None,
        report=rep,
    )
