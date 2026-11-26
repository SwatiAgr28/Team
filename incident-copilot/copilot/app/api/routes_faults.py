# Phase 8: Fault injection proxy endpoints: list, toggle, evaluator logging, and event broadcasting
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
import httpx

from app.api.schemas import FaultItem, FaultsResponse, FaultToggleResponse
from app.config import DEMO_APP_URL
from app.events import publish

logger = logging.getLogger("copilot.api.faults")

router = APIRouter(prefix="/faults", tags=["faults"])

ALLOWED_FAULTS = {
    "cpu",
    "memleak",
    "pool_exhaust",
    "bad_deploy",
    "slow_db",
    "tcp_leak",
}


@router.get("", response_model=FaultsResponse)
async def list_faults():
    """Retrieve list of available faults and their current active states from demo application."""
    url = f"{DEMO_APP_URL}/_fault"
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(url)
            if resp.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail=f"Demo app fault endpoint returned HTTP {resp.status_code}",
                )
            data = resp.json()
            raw_faults = data.get("faults", [])
            faults = [
                FaultItem(
                    name=f["name"],
                    active=bool(f.get("active", False)),
                    description=f.get("description", ""),
                )
                for f in raw_faults
            ]
            return FaultsResponse(faults=faults)
    except httpx.RequestError as e:
        logger.error("Failed to connect to demo app at %s: %s", url, e)
        raise HTTPException(
            status_code=503,
            detail=f"Demo application unreachable at {url}: {e}",
        )


@router.post("/{name}/{state}", response_model=FaultToggleResponse)
async def toggle_fault(
    name: str,
    state: str,
    duration: Optional[int] = Query(default=None, ge=1, le=3600),
):
    """Toggle a demo application fault ON or OFF with optional auto-reset duration."""
    fault_name = name.lower()
    action = state.lower()

    if fault_name not in ALLOWED_FAULTS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid fault '{name}'. Allowed faults: {sorted(list(ALLOWED_FAULTS))}",
        )

    if action not in ("on", "off"):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid state '{state}'. Allowed states: 'on', 'off'",
        )

    url = f"{DEMO_APP_URL}/_fault/{fault_name}/{action}"
    params = {}
    if duration is not None:
        params["duration"] = duration

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(url, params=params)
            if resp.status_code != 200:
                raise HTTPException(
                    status_code=502,
                    detail=f"Demo app returned HTTP {resp.status_code}: {resp.text}",
                )
            result = resp.json()

        # Log independent fault_events line for the evaluator (Section 10 requirement)
        logger.info(
            "fault_events: fault=%s action=%s duration=%s status=%s",
            fault_name,
            action,
            duration,
            result.get("status", "ok"),
        )

        is_active = (action == "on")

        # Broadcast fault_changed event across WebSockets
        publish(
            "fault_changed",
            {
                "fault": fault_name,
                "state": action,
                "active": is_active,
                "duration": duration,
            },
        )

        return FaultToggleResponse(
            name=fault_name,
            active=is_active,
            message=result.get("message", f"Fault '{fault_name}' set to {action}"),
        )
    except httpx.RequestError as e:
        logger.error("Failed to connect to demo app at %s: %s", url, e)
        raise HTTPException(
            status_code=503,
            detail=f"Demo application unreachable at {url}: {e}",
        )
