# Phase 2: Demo app FastAPI entrypoint and endpoints
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import os
import random
import sys
import time
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
import psycopg
from psycopg_pool import ConnectionPool, PoolTimeout
import psutil

from faults import FaultManager
from metrics import get_metrics_snapshot

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://copilot:copilot@localhost:5433/copilot")
LOG_FILE = os.getenv("LOG_FILE", "/logs/app.log")
CHANGES_FILE = os.getenv("CHANGES_FILE", "/logs/changes.log")
POOL_SIZE = int(os.getenv("POOL_SIZE", "5"))
MAX_FAULT_SECONDS = int(os.getenv("MAX_FAULT_SECONDS", "300"))

# Global states
pool: Optional[ConnectionPool] = None
faults_manager: Optional[FaultManager] = None
start_time: float = time.time()


def ensure_directories():
    for f in (LOG_FILE, CHANGES_FILE):
        dirname = os.path.dirname(f)
        if dirname:
            os.makedirs(dirname, exist_ok=True)


def emit_log(level: str, message: str):
    """Write structured log to LOG_FILE and stdout.
    
    Format: <ISO8601 with ms and Z> <LEVEL> shop <message>
    """
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    line = f"{now_iso} {level} shop {message}\n"
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
    except Exception:
        pass
    sys.stdout.write(line)
    sys.stdout.flush()


def emit_change(text: str):
    """Append change entry to CHANGES_FILE.
    
    Format: <ISO8601 with ms and Z> <text>
    """
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    line = f"{now_iso} {text}\n"
    try:
        with open(CHANGES_FILE, "a", encoding="utf-8") as f:
            f.write(line)
            f.flush()
    except Exception:
        pass
    sys.stdout.write(f"CHANGE: {line}")
    sys.stdout.flush()


def init_db(cp: ConnectionPool):
    """Ensure products table exists and seeds 50 rows if empty."""
    with cp.connection(timeout=5.0) as conn:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS products (
                    id SERIAL PRIMARY KEY,
                    name TEXT NOT NULL,
                    price INT NOT NULL
                );
            """)
            cur.execute("SELECT COUNT(*) FROM products;")
            row = cur.fetchone()
            count = row[0] if row else 0
            if count == 0:
                products_to_seed = [
                    (f"Product {i}", 100 + (i * 15)) for i in range(1, 51)
                ]
                cur.executemany(
                    "INSERT INTO products (name, price) VALUES (%s, %s);",
                    products_to_seed,
                )
                conn.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pool, faults_manager, start_time
    start_time = time.time()
    ensure_directories()
    # Prime CPU percent measurement
    try:
        psutil.Process().cpu_percent(interval=None)
    except Exception:
        pass

    # Initialize connection pool
    try:
        pool = ConnectionPool(
            conninfo=DATABASE_URL,
            min_size=1,
            max_size=POOL_SIZE,
            timeout=1.0,
            open=True,
        )
        init_db(pool)
    except Exception as e:
        sys.stderr.write(f"Warning: Failed to connect to DB during startup: {e}\n")

    faults_manager = FaultManager(
        pool=pool,
        log_emitter=emit_log,
        change_emitter=emit_change,
        max_fault_seconds=MAX_FAULT_SECONDS,
    )

    emit_log("INFO", f"demo_app service started on port 8001 (pool_size={POOL_SIZE})")

    yield

    # Teardown
    if faults_manager:
        faults_manager.stop_all()
    if pool:
        try:
            pool.close()
        except Exception:
            pass


app = FastAPI(title="Incident Copilot Demo App", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/products")
async def get_products(request: Request, user: int = 1):
    start = time.perf_counter()
    status_code = 200

    try:
        is_slow_db = faults_manager.is_active("slow_db") if faults_manager else False

        def _fetch_from_db():
            # Use connection with timeout
            with pool.connection(timeout=0.8) as conn:
                with conn.cursor() as cur:
                    if is_slow_db:
                        cur.execute("SELECT pg_sleep(1.5);")
                    cur.execute("SELECT id, name, price FROM products LIMIT 10;")
                    return cur.fetchall()

        rows = await asyncio.to_thread(_fetch_from_db)
        products = [{"id": r[0], "name": r[1], "price": r[2]} for r in rows]
        return {"products": products}

    except (PoolTimeout, TimeoutError) as pe:
        status_code = 503
        emit_log("ERROR", "db error: PoolTimeout")
        return JSONResponse(status_code=503, content={"error": "db error: PoolTimeout"})
    except Exception as e:
        err_msg = str(e)
        if "timeout" in err_msg.lower() or "pool" in err_msg.lower():
            status_code = 503
            emit_log("ERROR", "db error: PoolTimeout")
            return JSONResponse(status_code=503, content={"error": "db error: PoolTimeout"})
        status_code = 500
        emit_log("ERROR", f"db error: {err_msg}")
        return JSONResponse(status_code=500, content={"error": err_msg})
    finally:
        latency_ms = max(1, int((time.perf_counter() - start) * 1000))
        level = "ERROR" if status_code >= 500 else ("WARNING" if status_code >= 400 else "INFO")
        emit_log(level, f"GET /products {status_code} {latency_ms}ms user={user}")


@app.post("/checkout")
async def checkout(request: Request, user: int = 1):
    start = time.perf_counter()
    status_code = 200

    # Check bad_deploy fault: 60% failure with NullPointer in CheckoutHandler
    if faults_manager and faults_manager.is_active("bad_deploy") and random.random() < 0.6:
        order_id = random.randint(1000, 9999)
        latency_ms = max(1, int((time.perf_counter() - start) * 1000))
        emit_log("ERROR", f"NullPointer in CheckoutHandler order_id={order_id}")
        emit_log("ERROR", f"POST /checkout 500 {latency_ms}ms user={user}")
        return JSONResponse(
            status_code=500,
            content={"error": "NullPointer in CheckoutHandler", "order_id": order_id},
        )

    try:
        def _check_db():
            with pool.connection(timeout=0.8) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1;")
                    return cur.fetchone()

        await asyncio.to_thread(_check_db)
        return {"status": "paid", "user": user}

    except (PoolTimeout, TimeoutError) as pe:
        status_code = 503
        emit_log("ERROR", "db error: PoolTimeout")
        return JSONResponse(status_code=503, content={"error": "db error: PoolTimeout"})
    except Exception as e:
        err_msg = str(e)
        if "timeout" in err_msg.lower() or "pool" in err_msg.lower():
            status_code = 503
            emit_log("ERROR", "db error: PoolTimeout")
            return JSONResponse(status_code=503, content={"error": "db error: PoolTimeout"})
        status_code = 500
        emit_log("ERROR", f"db error: {err_msg}")
        return JSONResponse(status_code=500, content={"error": err_msg})
    finally:
        if status_code != 500:  # avoid double logging for bad_deploy
            latency_ms = max(1, int((time.perf_counter() - start) * 1000))
            level = "ERROR" if status_code >= 500 else ("WARNING" if status_code >= 400 else "INFO")
            emit_log(level, f"POST /checkout {status_code} {latency_ms}ms user={user}")


@app.get("/_metrics")
async def get_metrics():
    return get_metrics_snapshot(pool, faults_manager, start_time)


@app.get("/_fault")
async def list_faults():
    if not faults_manager:
        raise HTTPException(status_code=500, detail="Fault manager not initialized")
    return {"faults": faults_manager.get_fault_list()}


@app.post("/_fault/{name}/{action}")
async def toggle_fault(name: str, action: str, duration: Optional[int] = Query(None)):
    if not faults_manager:
        raise HTTPException(status_code=500, detail="Fault manager not initialized")
    valid_faults = ["cpu", "memleak", "pool_exhaust", "bad_deploy", "slow_db", "tcp_leak"]
    if name not in valid_faults:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid fault name '{name}'. Must be one of {valid_faults}",
        )
    if action not in ["on", "off"]:
        raise HTTPException(status_code=400, detail="Action must be 'on' or 'off'")

    try:
        active = faults_manager.toggle_fault(name, action, duration)
        return {"fault": name, "action": action, "active": active}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
