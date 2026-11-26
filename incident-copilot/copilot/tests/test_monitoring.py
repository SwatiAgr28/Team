# Phase 6: Unit tests for Metrics Sampler, DB Stats, TCP Stats, and Changes Ingestion
from datetime import datetime, timezone
import json
import os
import tempfile
from unittest.mock import MagicMock, patch
import pytest

from app.db import (
    fetch_all,
    fetch_one,
    get_latest_db_sample,
    get_latest_metrics_sample,
    init_pool,
    insert_change,
    insert_db_sample,
    insert_metrics_sample,
)
from app.events import subscribe
from app.monitoring.dbstats import collect_db_stats, get_db_pool_stats
from app.monitoring.sampler import MetricsSampler
from app.monitoring.system import get_copilot_host_metrics
from app.monitoring.tcp import (
    TCP_STATES,
    get_tcp_stats,
    parse_proc_net_tcp_file,
    parse_ss_fallback,
)


@pytest.fixture(scope="module", autouse=True)
def setup_db():
    init_pool()


class TestTCPStats:
    """Test TCP socket stats parsing from /proc and ss."""

    def test_parse_proc_net_tcp_file(self):
        sample_proc_tcp = (
            "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
            "   0: 0100007F:0050 00000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 12345 1 0000000000000000 100 0 0 10 0\n"
            "   1: 0100007F:1F90 0100007F:238B 01 00000000:00000000 00:00000000 00000000  1000        0 12346 1 0000000000000000 20 4 30 10 -1\n"
            "   2: 0100007F:1F90 0100007F:238C 06 00000000:00000000 00:00000000 00000000  1000        0 12347 1 0000000000000000 20 4 30 10 -1\n"
            "   3: 0100007F:1F90 0100007F:238D 08 00000000:00000000 00:00000000 00000000  1000        0 12348 1 0000000000000000 20 4 30 10 -1\n"
        )
        with tempfile.NamedTemporaryFile("w+", delete=False) as f:
            f.write(sample_proc_tcp)
            temp_path = f.name

        try:
            counts = {name: 0 for name in TCP_STATES.values()}
            ok = parse_proc_net_tcp_file(temp_path, counts)
            assert ok is True
            assert counts["LISTEN"] == 1
            assert counts["ESTABLISHED"] == 1
            assert counts["TIME_WAIT"] == 1
            assert counts["CLOSE_WAIT"] == 1
            assert counts["SYN_SENT"] == 0
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_parse_ss_fallback(self):
        sample_ss_output = (
            "State      Recv-Q Send-Q Local Address:Port               Peer Address:Port\n"
            "LISTEN     0      128          0.0.0.0:8000                    0.0.0.0:*\n"
            "ESTAB      0      0          127.0.0.1:8000                  127.0.0.1:45322\n"
            "TIME-WAIT  0      0          127.0.0.1:8000                  127.0.0.1:45324\n"
            "CLOSE-WAIT 0      0          127.0.0.1:8000                  127.0.0.1:45326\n"
        )
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = sample_ss_output

        with patch("subprocess.run", return_value=mock_proc):
            counts = parse_ss_fallback()
            assert counts is not None
            assert counts["LISTEN"] == 1
            assert counts["ESTABLISHED"] == 1
            assert counts["TIME_WAIT"] == 1
            assert counts["CLOSE_WAIT"] == 1

    def test_get_tcp_stats_keys(self):
        stats = get_tcp_stats()
        assert isinstance(stats, dict)
        for state_name in TCP_STATES.values():
            assert state_name in stats
            assert isinstance(stats[state_name], int)
            assert stats[state_name] >= 0


class TestSystemMetrics:
    """Test Copilot host metrics collection."""

    def test_get_copilot_host_metrics(self):
        mock_pool = {"size": 5, "in_use": 1, "waiting": 0}
        metrics = get_copilot_host_metrics(pool_stats=mock_pool)

        assert metrics["source"] == "copilot_host"
        assert isinstance(metrics["ts"], datetime)
        assert isinstance(metrics["cpu_pct"], (int, float))
        assert isinstance(metrics["mem_pct"], (int, float))
        assert isinstance(metrics["mem_rss_mb"], (int, float))
        assert isinstance(metrics["threads"], int)
        assert isinstance(metrics["load1"], (int, float))
        assert isinstance(metrics["tcp"], dict)
        assert "ESTABLISHED" in metrics["tcp"]
        assert metrics["pool"] == mock_pool
        assert isinstance(metrics["extra"], dict)


class TestDBStats:
    """Test PostgreSQL database activity and pool stats."""

    def test_collect_db_stats_real(self):
        stats = collect_db_stats()
        assert isinstance(stats["ts"], datetime)
        assert isinstance(stats["active"], int)
        assert isinstance(stats["idle"], int)
        assert isinstance(stats["idle_in_tx"], int)
        assert isinstance(stats["waiting_locks"], int)
        assert isinstance(stats["longest_query_s"], (int, float))
        assert isinstance(stats["sample_queries"], list)
        assert stats["active"] >= 0
        assert stats["idle"] >= 0
        assert stats["waiting_locks"] >= 0

    def test_get_db_pool_stats(self):
        stats = get_db_pool_stats()
        assert stats is not None
        assert "size" in stats
        assert "in_use" in stats
        assert "waiting" in stats
        assert stats["size"] > 0


class TestMetricsSampler:
    """Test background sampler and fault tolerance."""

    def test_sample_demo_app_success(self):
        sampler = MetricsSampler(demo_app_url="http://mock-demo:8001")
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "cpu_pct": 25.5,
            "mem_pct": 33.1,
            "rss_mb": 42.0,
            "threads": 8,
            "load1": 1.2,
            "tcp": {"ESTABLISHED": 12},
            "pool": {"size": 5, "in_use": 2, "waiting": 0},
            "faults": ["slow_db"],
            "uptime_s": 120.0,
        }

        with patch("httpx.Client.get", return_value=mock_response):
            sample = sampler.sample_demo_app()
            assert sample["source"] == "demo_app"
            assert sample["cpu_pct"] == 25.5
            assert sample["mem_pct"] == 33.1
            assert sample["mem_rss_mb"] == 42.0
            assert sample["threads"] == 8
            assert sample["tcp"] == {"ESTABLISHED": 12}
            assert sample["pool"] == {"size": 5, "in_use": 2, "waiting": 0}
            assert sample["extra"]["faults"] == ["slow_db"]
            assert sample["extra"]["uptime_s"] == 120.0

    def test_sample_demo_app_failure_tolerance(self):
        sampler = MetricsSampler(demo_app_url="http://invalid-host-definitely-down:9999")
        # Should not throw exception, must return null values and extra.error
        sample = sampler.sample_demo_app()

        assert sample["source"] == "demo_app"
        assert sample["cpu_pct"] is None
        assert sample["mem_pct"] is None
        assert sample["mem_rss_mb"] is None
        assert sample["threads"] is None
        assert sample["load1"] is None
        assert sample["tcp"] is None
        assert sample["pool"] is None
        assert "error" in sample["extra"]
        assert len(sample["extra"]["error"]) > 0

    def test_sample_once_cycle_and_persistence(self):
        sampler = MetricsSampler(demo_app_url="http://localhost:8001")
        events_received = []

        def on_metrics(evt):
            events_received.append(evt)

        subscribe("metrics", on_metrics)

        # Mock demo_app HTTP request to return fixed values
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "cpu_pct": 14.2,
            "mem_pct": 22.0,
            "rss_mb": 50.0,
            "threads": 5,
            "load1": 0.4,
            "tcp": {"ESTABLISHED": 5},
            "pool": {"size": 5, "in_use": 1, "waiting": 0},
            "faults": [],
            "uptime_s": 300.0,
        }

        with patch("httpx.Client.get", return_value=mock_resp):
            payload = sampler.sample_once()

        assert "demo_app" in payload
        assert "copilot_host" in payload
        assert "db" in payload
        assert sampler.sampling_cycles == 1
        assert sampler.samples_collected == 1
        assert sampler.records_persisted == 3  # 1 demo_app + 1 copilot_host + 1 db_samples
        assert len(events_received) >= 1

        # Check DB persistence
        latest_demo = get_latest_metrics_sample("demo_app")
        assert latest_demo is not None
        assert latest_demo["source"] == "demo_app"
        assert latest_demo["cpu_pct"] == 14.2

        latest_host = get_latest_metrics_sample("copilot_host")
        assert latest_host is not None
        assert latest_host["source"] == "copilot_host"

        latest_db = get_latest_db_sample()
        assert latest_db is not None
        assert isinstance(latest_db["active"], int)

    def test_sampler_start_stop_lifecycle(self):
        sampler = MetricsSampler(interval_seconds=0.1)
        assert sampler.running is False
        sampler.start()
        assert sampler.running is True
        assert sampler._thread is not None
        assert sampler._thread.is_alive()

        sampler.stop()
        assert sampler.running is False


class TestChangesIngestion:
    """Test changes ingestion and deduplication."""

    def test_insert_change_deduplication(self):
        import uuid
        test_ts = datetime(2026, 11, 22, 12, 0, 0, tzinfo=timezone.utc)
        unique_suffix = str(uuid.uuid4())[:8]
        test_text = f"test-phase6-change-{unique_suffix}: deploy v2.0"

        # First insert should succeed
        inserted1 = insert_change(test_ts, test_text)
        assert inserted1 is True

        # Second insert with identical ts and text should be deduplicated
        inserted2 = insert_change(test_ts, test_text)
        assert inserted2 is False

        # Verify exactly 1 row exists in DB
        rows = fetch_all("SELECT id, text FROM changes WHERE ts = %s AND text = %s;", (test_ts, test_text))
        assert len(rows) == 1
        assert rows[0][1] == test_text
