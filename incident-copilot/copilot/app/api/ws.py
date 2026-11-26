# Phase 8: WebSocket subscription endpoint /ws with bounded queues, backpressure handling, and heartbeat
import asyncio
from datetime import datetime, timezone
import json
import logging
from typing import Dict, Optional, Set

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.events import subscribe

logger = logging.getLogger("copilot.ws")

router = APIRouter()


class ClientConnection:
    """Represents a connected WebSocket client with a bounded event queue."""

    def __init__(self, websocket: WebSocket, maxsize: int = 100):
        self.websocket = websocket
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=maxsize)
        self.send_task: Optional[asyncio.Task] = None
        self.closed = False

    def push(self, message: str):
        """Push message into bounded queue; drop oldest message on backpressure."""
        if self.closed:
            return
        try:
            self.queue.put_nowait(message)
        except asyncio.QueueFull:
            try:
                # Drop oldest event to relieve backpressure
                self.queue.get_nowait()
            except Exception:
                pass
            try:
                self.queue.put_nowait(message)
            except Exception:
                pass


class WebSocketManager:
    """Manages active WebSocket client connections, background heartbeat, and event broadcasting."""

    def __init__(self, queue_capacity: int = 100):
        self.queue_capacity = queue_capacity
        self.clients: Dict[WebSocket, ClientConnection] = {}
        self._subscribed = False
        self._heartbeat_task: Optional[asyncio.Task] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def setup_event_subscriptions(self):
        """Wire event bus subscriptions to broadcast across active WebSockets."""
        if self._subscribed:
            return
        self._subscribed = True

        event_types = [
            "log_rate",
            "window_score",
            "incident_opened",
            "incident_updated",
            "incident_closed",
            "rca_started",
            "rca_step",
            "rca_completed",
            "rca_failed",
            "metrics",
            "change",
            "fault_changed",
            "savings",
            "detector_state",
        ]

        for et in event_types:
            def make_handler(event_type):
                def handler(data):
                    self.broadcast_event(event_type, data)
                return handler

            subscribe(et, make_handler(et))

    async def connect(self, websocket: WebSocket) -> ClientConnection:
        """Accept new WebSocket, register client connection, and start sender task."""
        await websocket.accept()
        client = ClientConnection(websocket, maxsize=self.queue_capacity)
        self.clients[websocket] = client
        self._loop = asyncio.get_running_loop()

        # Start sender task
        client.send_task = asyncio.create_task(self._client_sender(client))

        # Start heartbeat if not running
        if self._heartbeat_task is None or self._heartbeat_task.done():
            self._heartbeat_task = asyncio.create_task(self._heartbeat_loop())

        logger.info("WebSocket client connected (%d active)", len(self.clients))
        return client

    def disconnect(self, websocket: WebSocket):
        """Safely clean up and remove disconnected client."""
        client = self.clients.pop(websocket, None)
        if client:
            client.closed = True
            if client.send_task and not client.send_task.done():
                client.send_task.cancel()
        logger.info("WebSocket client disconnected (%d active)", len(self.clients))

    async def _client_sender(self, client: ClientConnection):
        """Worker task delivering queued events to the client socket."""
        try:
            while not client.closed:
                msg = await client.queue.get()
                await client.websocket.send_text(msg)
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        except Exception as e:
            logger.debug("Error sending to websocket client: %s", e)
        finally:
            self.disconnect(client.websocket)

    async def _heartbeat_loop(self):
        """15-second heartbeat loop broadcasting ping envelopes to all clients."""
        try:
            while True:
                await asyncio.sleep(15)
                if self.clients:
                    self.broadcast_event("ping", {})
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.debug("Heartbeat error: %s", e)

    def broadcast_event(self, event_type: str, data: any):
        """Format event envelope and enqueue for all connected clients."""
        if not self.clients:
            return

        envelope = {
            "type": event_type,
            "ts": datetime.now(timezone.utc).isoformat(),
            "data": data,
        }
        msg = json.dumps(envelope)

        for client in list(self.clients.values()):
            client.push(msg)


manager = WebSocketManager()
manager.setup_event_subscriptions()


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    client = await manager.connect(websocket)

    # Fetch live health snapshot for initial hello message
    from app.main import get_health_snapshot
    health_data = get_health_snapshot()

    hello_envelope = {
        "type": "hello",
        "ts": datetime.now(timezone.utc).isoformat(),
        "data": health_data,
    }
    client.push(json.dumps(hello_envelope))

    try:
        while True:
            # Listen for client frames (ping/pong or messages)
            msg = await websocket.receive_text()
            if msg.strip().lower() in ("ping", '{"type":"ping"}'):
                pong_envelope = {
                    "type": "pong",
                    "ts": datetime.now(timezone.utc).isoformat(),
                    "data": {},
                }
                client.push(json.dumps(pong_envelope))
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.debug("WebSocket session exception: %s", e)
        manager.disconnect(websocket)
