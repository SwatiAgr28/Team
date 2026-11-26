# Phase 3: Parser and Drain3 clustering unit tests
from datetime import datetime, timezone
import pytest

from app.pipeline.parser import LogParser


@pytest.fixture
def parser():
    """Create a fresh LogParser with in-memory state for testing."""
    return LogParser(state_file_path=None)


def test_iso_z_timestamps_parsed(parser):
    """Verify ISO timestamps with 'Z' suffix are parsed into timezone-aware UTC datetimes."""
    line = "2026-11-14T10:00:00.123Z INFO shop GET /products 200 12ms user=42"
    parsed = parser.parse_line(line)

    assert parsed is not None
    assert parsed.ts.tzinfo is not None
    assert parsed.ts.year == 2026
    assert parsed.ts.month == 11
    assert parsed.ts.day == 14
    assert parsed.ts.hour == 10
    assert parsed.ts.minute == 0
    assert parsed.ts.second == 0
    assert parsed.ts.microsecond == 123000
    assert parsed.level == "INFO"
    assert parsed.service == "shop"


def test_masking_produces_one_template_for_varying_ids_and_latencies(parser):
    """Verify masking collapses varying user IDs, latencies, and counts into a single template."""
    line1 = "2026-11-14T10:00:00.100Z INFO shop GET /products 200 12ms user=42"
    line2 = "2026-11-14T10:00:01.200Z INFO shop GET /products 200 450ms user=999"
    line3 = "2026-11-14T10:00:02.300Z INFO shop GET /products 200 5ms user=1"

    p1 = parser.parse_line(line1)
    p2 = parser.parse_line(line2)
    p3 = parser.parse_line(line3)

    assert p1 is not None and p2 is not None and p3 is not None
    assert p1.template_id == p2.template_id == p3.template_id
    assert p1.template == p2.template == p3.template
    assert "user=<ID>" in p1.template
    assert "<MS>" in p1.template
    assert p1.is_new_template is True
    assert p2.is_new_template is False
    assert p3.is_new_template is False


def test_error_template_differs(parser):
    """Verify that distinct error and fault templates yield different template clusters."""
    p_req = parser.parse_line("2026-11-14T10:00:00.000Z INFO shop GET /products 200 12ms user=1")
    p_db_err = parser.parse_line("2026-11-14T10:00:01.000Z ERROR shop db error: PoolTimeout")
    p_null_ptr = parser.parse_line("2026-11-14T10:00:02.000Z ERROR shop NullPointer in CheckoutHandler order_id=4521")
    p_cpu_fault = parser.parse_line("2026-11-14T10:00:03.000Z WARNING shop worker threads busy-looping")
    p_cache_grow = parser.parse_line("2026-11-14T10:00:04.000Z WARNING shop cache size growing entries=5")

    templates = {
        p_req.template_id,
        p_db_err.template_id,
        p_null_ptr.template_id,
        p_cpu_fault.template_id,
        p_cache_grow.template_id,
    }
    # All 5 different types of log messages must produce distinct clusters
    assert len(templates) == 5

    assert "order_id=<ID>" in p_null_ptr.template
    assert "entries=<NUM>" in p_cache_grow.template
    assert p_db_err.template == "db error: PoolTimeout"


def test_http_fields_extracted(parser):
    """Verify HTTP method, path, status, and latency_ms are extracted into typed fields."""
    line_http = "2026-11-14T10:00:00.000Z INFO shop GET /products 200 18ms user=5"
    parsed_http = parser.parse_line(line_http)

    assert parsed_http is not None
    assert parsed_http.method == "GET"
    assert parsed_http.path == "/products"
    assert parsed_http.status == 200
    assert parsed_http.latency_ms == 18

    # Non-HTTP line
    line_non_http = "2026-11-14T10:00:01.000Z WARNING shop upstream timeout host=sink"
    parsed_non_http = parser.parse_line(line_non_http)

    assert parsed_non_http is not None
    assert parsed_non_http.method is None
    assert parsed_non_http.path is None
    assert parsed_non_http.status is None
    assert parsed_non_http.latency_ms is None


def test_garbage_lines_ignored(parser):
    """Verify unparsable/garbage lines are counted in parse_errors, return None, and never crash."""
    garbage_samples = [
        "this is complete garbage",
        "2026-11-14 missing level and service",
        "ERROR shop without a timestamp",
        "",
        "    ",
        "!!! @@@ ###",
    ]

    initial_errors = parser.parse_errors
    for g in garbage_samples:
        res = parser.parse_line(g)
        assert res is None

    # Blank lines are skipped without error; non-blank garbage lines increment parse_errors
    assert parser.parse_errors > initial_errors


def test_level_hint_tracks_highest_severity(parser):
    """Verify template level hint escalates when seen with higher severity."""
    # First seen as INFO
    p1 = parser.parse_line("2026-11-14T10:00:00.000Z INFO shop worker threads busy-looping")
    t_id = p1.template_id
    assert parser.get_level_hint(t_id) == "INFO"

    # Escalated to WARNING
    parser.parse_line("2026-11-14T10:00:01.000Z WARNING shop worker threads busy-looping")
    assert parser.get_level_hint(t_id) == "WARNING"

    # Escalated to ERROR
    parser.parse_line("2026-11-14T10:00:02.000Z ERROR shop worker threads busy-looping")
    assert parser.get_level_hint(t_id) == "ERROR"

    # Demotion attempt with INFO should keep ERROR
    parser.parse_line("2026-11-14T10:00:03.000Z INFO shop worker threads busy-looping")
    assert parser.get_level_hint(t_id) == "ERROR"
