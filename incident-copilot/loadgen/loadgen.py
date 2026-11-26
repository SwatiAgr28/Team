# Phase 2: Poisson load generator implementation
import asyncio
import os
import random
import sys
import httpx

TARGET = os.getenv("TARGET", "http://demo_app:8001").rstrip("/")
RPS = float(os.getenv("RPS", "8.0"))


async def wait_for_target(client: httpx.AsyncClient):
    print(f"Waiting for target {TARGET}/health to become ready...", flush=True)
    for _ in range(60):
        try:
            resp = await client.get(f"{TARGET}/health", timeout=2.0)
            if resp.status_code == 200:
                print(f"Target {TARGET} is healthy. Starting load traffic.", flush=True)
                return
        except Exception:
            await asyncio.sleep(1.0)
    print("Warning: target health check timed out, proceeding anyway.", flush=True)


async def send_request(client: httpx.AsyncClient):
    user_id = random.randint(1, 200)
    try:
        # 75% GET /products, 25% POST /checkout
        if random.random() < 0.75:
            await client.get(f"{TARGET}/products?user={user_id}", timeout=5.0)
        else:
            await client.post(f"{TARGET}/checkout?user={user_id}", timeout=5.0)
    except Exception:
        # Swallow errors per Section 7.5 to avoid noisy stdout
        pass


async def main():
    print(f"Load generator initialized: target={TARGET}, RPS={RPS}", flush=True)
    limits = httpx.Limits(max_connections=100, max_keepalive_connections=20)
    async with httpx.AsyncClient(limits=limits) as client:
        await wait_for_target(client)

        while True:
            # Poisson arrival delay
            delay = random.expovariate(RPS)
            await asyncio.sleep(delay)
            asyncio.create_task(send_request(client))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
