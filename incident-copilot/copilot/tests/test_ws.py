# Phase 8: WebSocket endpoint and broadcast manager unit tests
import asyncio
import json
import pytest
from starlette.testclient import TestClient

from app.api.ws import ClientConnection, WebSocketManager, manager
from app.events import publish
from app.main import app


def test_ws_connection_and_hello():
    """Verify WebSocket connection immediately receives hello greeting with health data."""
    client = TestClient(app)
    with client.websocket_connect("/ws") as websocket:
        raw_hello = websocket.receive_text()
        hello = json.loads(raw_hello)
        assert hello["type"] == "hello"
        assert "ts" in hello
        assert "data" in hello
        data = hello["data"]
        assert "ok" in data
        assert "detector" in data
        assert "collector" in data


def test_ws_receive_published_event():
    """Verify connected WebSocket receives events published to the event bus."""
    client = TestClient(app)
    with client.websocket_connect("/ws") as websocket:
        # Read hello first
        websocket.receive_text()

        # Publish a test window_score event
        test_payload = {
            "score": 0.88,
            "threshold": 0.65,
            "is_anomaly": True,
            "window_start": "2026-11-22T10:00:00Z",
            "window_end": "2026-11-22T10:00:10Z",
        }
        publish("window_score", test_payload)

        raw_event = websocket.receive_text()
        event = json.loads(raw_event)
        assert event["type"] == "window_score"
        assert "ts" in event
        assert event["data"]["score"] == 0.88
        assert event["data"]["is_anomaly"] is True


def test_ws_all_event_types_broadcast():
    """Verify all 14 specified event types are handled and broadcast."""
    client = TestClient(app)
    with client.websocket_connect("/ws") as websocket:
        websocket.receive_text()  # Hello

        event_types = [
            ("log_rate", {"rate": 8.5}),
            ("window_score", {"score": 0.45}),
            ("incident_opened", {"incident_id": 991, "title": "Test Open"}),
            ("incident_updated", {"incident_id": 991, "severity": "high"}),
            ("incident_closed", {"incident_id": 991, "status": "resolved"}),
            ("rca_started", {"incident_id": 991, "mode": "mock"}),
            ("rca_step", {"incident_id": 991, "idx": 1}),
            ("rca_completed", {"incident_id": 991, "status": "done"}),
            ("rca_failed", {"incident_id": 991, "error": "test failure"}),
            ("metrics", {"demo_app": {"cpu": 12.0}}),
            ("change", {"text": "deploy v1.0"}),
            ("fault_changed", {"fault": "cpu", "active": True}),
            ("savings", {"llm_calls": 1}),
            ("detector_state", {"state": "ready"}),
        ]

        for et, sample_data in event_types:
            publish(et, sample_data)
            msg = json.loads(websocket.receive_text())
            assert msg["type"] == et
            assert msg["data"] == sample_data


def test_ws_client_ping_pong():
    """Verify client sending ping receives a pong response."""
    client = TestClient(app)
    with client.websocket_connect("/ws") as websocket:
        websocket.receive_text()  # Hello

        websocket.send_text("ping")
        resp = json.loads(websocket.receive_text())
        assert resp["type"] == "pong"
        assert "ts" in resp


def test_ws_multiple_clients():
    """Verify broadcast delivers messages to multiple simultaneous client connections."""
    client = TestClient(app)
    with client.websocket_connect("/ws") as ws1, client.websocket_connect("/ws") as ws2:
        ws1.receive_text()  # Hello 1
        ws2.receive_text()  # Hello 2

        test_data = {"text": "broadcast message to all"}
        publish("change", test_data)

        msg1 = json.loads(ws1.receive_text())
        msg2 = json.loads(ws2.receive_text())

        assert msg1["type"] == "change"
        assert msg1["data"] == test_data
        assert msg2["type"] == "change"
        assert msg2["data"] == test_data


def test_ws_bounded_queue_backpressure():
    """Verify bounded queue drops oldest messages on backpressure."""
    class DummyWS:
        pass

    dummy = DummyWS()
    conn = ClientConnection(dummy, maxsize=3)

    # Push 5 messages into queue of maxsize=3
    for i in range(5):
        conn.push(json.dumps({"msg": i}))

    assert conn.queue.qsize() == 3

    # Messages in queue should be 2, 3, 4 (0 and 1 dropped)
    items = []
    while not conn.queue.empty():
        items.append(json.loads(conn.queue.get_nowait())["msg"])

    assert items == [2, 3, 4]


def test_ws_dead_client_cleanup():
    """Verify disconnected sockets are cleaned up from active clients."""
    client = TestClient(app)
    initial_count = len(manager.clients)

    with client.websocket_connect("/ws") as ws:
        ws.receive_text()  # Hello
        assert len(manager.clients) == initial_count + 1

    # After exiting with block, socket is disconnected
    assert len(manager.clients) == initial_count
