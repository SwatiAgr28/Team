# Phase 7: Mock RCA analyzer unit tests (Section 9.5)
import pytest

from app.agent.mock_analyzer import analyze_evidence_bundle
from app.agent.schema import EvidenceItem, RootCauseResult


class TestMockAnalyzer:
    def test_classify_bad_deployment(self):
        bundle = {
            "overview": {"title": "Error spike on POST /checkout", "started_at": "2026-11-22T10:00:00Z"},
            "changes": [{"ts": "2026-11-22T09:58:00Z", "text": "deploy v1.4.2 released (checkout refactor)"}],
            "endpoints": {
                "during": {
                    "POST /checkout": {"requests": 100, "errors": 60, "error_rate": 0.60, "p95_ms": 120.0},
                    "GET /products": {"requests": 300, "errors": 0, "error_rate": 0.0, "p95_ms": 15.0},
                }
            },
            "logs": [{"level": "ERROR", "message": "NullPointer in CheckoutHandler order_id=42"}],
            "system": {},
            "db": {},
            "tcp": {},
        }
        res = analyze_evidence_bundle(bundle)
        assert res.category == "bad_deployment"
        assert res.confidence >= 0.75
        assert any(e.source == "changes" for e in res.evidence)
        assert any(e.source == "logs" for e in res.evidence)
        assert len(res.remediation) >= 1
        assert "v1.4.1" in res.remediation[0].command or "rollout undo" in res.remediation[0].command

    def test_classify_cpu_saturation(self):
        bundle = {
            "overview": {"title": "Latency anomaly on GET /products", "started_at": "2026-11-22T10:00:00Z"},
            "changes": [{"ts": "2026-11-22T09:59:00Z", "text": "cpu saturation fault enabled"}],
            "system": {
                "pre_incident": {"demo_app": {"cpu_avg": 2.0}},
                "during_incident": {"demo_app": {"cpu_avg": 95.0, "cpu_max": 99.5}},
            },
            "endpoints": {
                "during": {
                    "GET /products": {"requests": 150, "errors": 0, "p95_ms": 850.0},
                    "POST /checkout": {"requests": 50, "errors": 0, "p95_ms": 920.0},
                }
            },
            "logs": [],
            "db": {},
            "tcp": {},
        }
        res = analyze_evidence_bundle(bundle)
        assert res.category == "cpu_saturation"
        assert res.confidence >= 0.75
        assert any("cpu" in e.observation.lower() for e in res.evidence)

    def test_classify_memory_leak(self):
        bundle = {
            "overview": {"title": "System anomaly", "started_at": "2026-11-22T10:00:00Z"},
            "changes": [{"ts": "2026-11-22T09:59:00Z", "text": "memory leak fault enabled"}],
            "system": {
                "pre_incident": {"demo_app": {"rss_avg": 65.0}},
                "during_incident": {"demo_app": {"rss_min": 65.0, "rss_max": 210.0, "rss_avg": 140.0}},
            },
            "logs": [{"level": "WARNING", "message": "cache size growing: allocating 5 MB chunk"}],
            "endpoints": {"during": {}},
            "db": {},
            "tcp": {},
        }
        res = analyze_evidence_bundle(bundle)
        assert res.category == "memory_leak"
        assert res.confidence >= 0.75
        assert any(e.source == "metrics" for e in res.evidence)

    def test_classify_db_connection_pool_exhaustion(self):
        bundle = {
            "overview": {"title": "Error spike on GET /products", "started_at": "2026-11-22T10:00:00Z"},
            "changes": [{"ts": "2026-11-22T09:59:00Z", "text": "connection pool exhaustion fault enabled"}],
            "db": {
                "during": {
                    "active_avg": 5.0,
                    "pool": {"size": 5, "in_use": 5, "waiting": 12},
                }
            },
            "logs": [
                {"level": "ERROR", "message": "db error: PoolTimeout"},
                {"level": "ERROR", "message": "POST /checkout 503 800ms"},
            ],
            "endpoints": {
                "during": {
                    "GET /products": {"requests": 100, "errors": 80, "error_rate": 0.8},
                    "POST /checkout": {"requests": 40, "errors": 35, "error_rate": 0.87},
                }
            },
            "system": {},
            "tcp": {},
        }
        res = analyze_evidence_bundle(bundle)
        assert res.category == "db_connection_pool_exhaustion"
        assert res.confidence >= 0.80

    def test_classify_slow_database(self):
        bundle = {
            "overview": {"title": "Latency anomaly on GET /products", "started_at": "2026-11-22T10:00:00Z"},
            "changes": [{"ts": "2026-11-22T09:59:00Z", "text": "DB maintenance: vacuum full started"}],
            "db": {
                "during": {
                    "longest_query_max": 1.5,
                    "sample_queries": ["SELECT pg_sleep(1.5);"],
                }
            },
            "endpoints": {
                "during": {
                    "GET /products": {"requests": 120, "errors": 0, "p95_ms": 2200.0},
                    "POST /checkout": {"requests": 30, "errors": 0, "p95_ms": 40.0},
                }
            },
            "system": {"during_incident": {"demo_app": {"cpu_avg": 5.0, "cpu_max": 8.0}}},
            "logs": [],
            "tcp": {},
        }
        res = analyze_evidence_bundle(bundle)
        assert res.category == "slow_database"
        assert res.confidence >= 0.75
        assert any(e.source == "db" for e in res.evidence)

    def test_classify_network_tcp_leak(self):
        bundle = {
            "overview": {"title": "System anomaly", "started_at": "2026-11-22T10:00:00Z"},
            "changes": [{"ts": "2026-11-22T09:59:00Z", "text": "tcp leak fault enabled"}],
            "tcp": {
                "before": {"ESTABLISHED": 8.0},
                "during": {"ESTABLISHED": 605.0},
            },
            "logs": [{"level": "INFO", "message": "upstream connection opened to sink server"}],
            "endpoints": {"during": {}},
            "system": {},
            "db": {},
        }
        res = analyze_evidence_bundle(bundle)
        assert res.category == "network_tcp_leak"
        assert res.confidence >= 0.75
        assert any(e.source == "tcp" for e in res.evidence)

    def test_confidence_cap_for_single_source(self):
        bundle = {
            "overview": {},
            "changes": [],
            "system": {},
            "db": {},
            "tcp": {
                "before": {"ESTABLISHED": 5.0},
                "during": {"ESTABLISHED": 500.0},
            },
            "endpoints": {},
            "logs": [],
        }
        # Only 1 evidence source ("tcp")
        res = analyze_evidence_bundle(bundle)
        distinct_sources = len({e.source for e in res.evidence})
        if distinct_sources < 2:
            assert res.confidence <= 0.60

    def test_confidence_cap_for_unknown(self):
        bundle = {
            "overview": {},
            "changes": [],
            "system": {},
            "db": {},
            "tcp": {},
            "endpoints": {},
            "logs": [],
        }
        res = analyze_evidence_bundle(bundle)
        assert res.category == "unknown"
        assert res.confidence <= 0.50
