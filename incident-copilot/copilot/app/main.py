# Phase 8: Main FastAPI application entrypoint with full routing, CORS, and standard error handling
from contextlib import asynccontextmanager
import logging
from typing import Any, Dict, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes_core import router as core_router
from app.api.routes_eval import router as eval_router
from app.api.routes_faults import router as faults_router
from app.api.routes_incidents import router as incidents_router
from app.api.routes_logs import router as logs_router
from app.api.routes_metrics import router as metrics_router
from app.api.schemas import HealthResponse, MetricsLatestResponse
from app.api.ws import router as ws_router
from app.config import settings
from app.db import close_pool, fetch_one, init_pool
from app.monitoring.sampler import MetricsSampler
from app.pipeline.baseline import BaselineTracker
from app.pipeline.collector import LogCollector
from app.pipeline.detector import AnomalyDetector
from app.pipeline.incidents import IncidentManager
from app.pipeline.parser import LogParser
from app.pipeline.windower import Window, Windower

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("copilot.main")

collector: Optional[LogCollector] = None
parser: Optional[LogParser] = None
windower: Optional[Windower] = None
detector: Optional[AnomalyDetector] = None
baseline_tracker: Optional[BaselineTracker] = None
incident_manager: Optional[IncidentManager] = None
sampler: Optional[MetricsSampler] = None


def get_health_snapshot() -> Dict[str, Any]:
    """Provide real-time health dictionary for REST health and WebSocket hello."""
    from app.api.routes_core import _get_health_dict
    return _get_health_dict()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global collector, parser, windower, detector, baseline_tracker, incident_manager, sampler
    logger.info("Starting Copilot backend services (Phases 1-8)...")

    # Initialize database pool
    init_pool()

    # Initialize components
    baseline_tracker = BaselineTracker()
    baseline_tracker.load_from_db()

    detector = AnomalyDetector(
        warmup_windows=settings.warmup_windows,
        min_threshold=settings.min_threshold,
        baseline_tracker=baseline_tracker,
    )

    incident_manager = IncidentManager(
        open_min_anomalous=settings.open_min_anomalous,
        merge_gap_seconds=settings.merge_gap_seconds,
        quiet_windows=settings.quiet_windows,
    )

    def handle_window_closed(win: Window):
        score_res = detector.score_window(win)
        incident_manager.process_window(win, score_res)

    windower = Windower(
        window_seconds=settings.window_seconds,
        grace_seconds=2.0,
        volume_cap=settings.volume_cap,
        on_window_closed=handle_window_closed,
    )
    windower.start()

    parser = LogParser()
    collector = LogCollector(
        parser=parser,
        on_log_parsed=windower.add_log,
    )
    collector.start()

    # Start periodic metrics sampler (every 5 seconds)
    sampler = MetricsSampler()
    sampler.start()

    yield

    # Teardown
    logger.info("Stopping Copilot backend services...")
    if sampler:
        sampler.stop()
    if collector:
        collector.stop()
    if windower:
        windower.stop()
    close_pool()


app = FastAPI(title="Incident Copilot Backend", lifespan=lifespan)

# CORS middleware (Section 10)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Standardized error responses (Section 10: {"error": {"code": "...", "message": "..."}})
@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    code = "HTTP_ERROR"
    if exc.status_code == 404:
        code = "NOT_FOUND"
    elif exc.status_code == 400:
        code = "BAD_REQUEST"
    elif exc.status_code == 409:
        code = "CONFLICT"
    elif exc.status_code == 422:
        code = "VALIDATION_ERROR"
    elif exc.status_code == 429:
        code = "RATE_LIMITED"
    elif exc.status_code == 502:
        code = "BAD_GATEWAY"
    elif exc.status_code == 503:
        code = "SERVICE_UNAVAILABLE"

    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": code, "message": str(exc.detail)}},
    )


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "VALIDATION_ERROR", "message": str(exc)}},
    )


# Attach routers
app.include_router(ws_router)
app.include_router(core_router, prefix="/api")
app.include_router(incidents_router, prefix="/api")
app.include_router(logs_router, prefix="/api")
app.include_router(metrics_router, prefix="/api")
app.include_router(faults_router, prefix="/api")
app.include_router(eval_router, prefix="/api")


# Root aliases
@app.get("/health", response_model=HealthResponse)
async def root_health():
    """Alternative health endpoint at root path."""
    from app.api.routes_core import get_health
    return await get_health()


@app.get("/metrics/latest", response_model=MetricsLatestResponse)
async def root_metrics_latest():
    """Alternative metrics/latest endpoint at root path."""
    from app.api.routes_metrics import get_metrics_latest
    return await get_metrics_latest()
