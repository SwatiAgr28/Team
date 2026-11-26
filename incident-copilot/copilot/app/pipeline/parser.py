# Phase 3: Line regex, field extraction, Drain3 clustering
from datetime import datetime, timezone
import logging
import os
import re
from typing import Any, Dict, Optional

from drain3 import TemplateMiner
from drain3.file_persistence import FilePersistence
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

from app.config import DRAIN3_STATE_PATH
from app.models import ParsedLog

logger = logging.getLogger("copilot.parser")

# Log line format: <ISO8601 with ms and Z> <LEVEL> <service> <message>
LINE_REGEX = re.compile(
    r"^(?P<ts>\S+)\s+(?P<level>[A-Z]+)\s+(?P<service>\S+)\s+(?P<msg>.*)$"
)

# HTTP request format: <METHOD> <path> <status> <latency>ms [extra]
HTTP_REGEX = re.compile(
    r"^(?P<method>GET|POST|PUT|DELETE|PATCH)\s+(?P<path>\S+)\s+(?P<status>\d{3})\s+(?P<lat>\d+)ms"
)

LEVEL_ORDER = {
    "DEBUG": 10,
    "INFO": 20,
    "WARNING": 30,
    "WARN": 30,
    "ERROR": 40,
    "CRITICAL": 50,
    "FATAL": 50,
}


class LogParser:
    """Parses raw log lines into structured ParsedLog instances and clusters templates with Drain3."""

    def __init__(self, state_file_path: Optional[str] = DRAIN3_STATE_PATH):
        self.state_file_path = state_file_path
        self.parse_errors: int = 0
        self.template_level_hints: Dict[int, str] = {}

        # Setup Drain3 miner
        config = TemplateMinerConfig()
        config.drain_sim_th = 0.5
        config.drain_depth = 4
        config.drain_max_clusters = 1000
        config.mask_prefix = ""
        config.mask_suffix = ""
        config.masking_instructions = [
            MaskingInstruction(r"user=\d+", "user=<ID>"),
            MaskingInstruction(r"order_id=\d+", "order_id=<ID>"),
            MaskingInstruction(r"\b\d+ms\b", "<MS>"),
            MaskingInstruction(r"\bcount=\d+", "count=<NUM>"),
            MaskingInstruction(r"entries=\d+", "entries=<NUM>"),
            MaskingInstruction(r"\b\d+\b", "<NUM>"),
        ]

        persistence_handler = None
        if self.state_file_path:
            try:
                parent_dir = os.path.dirname(self.state_file_path)
                if parent_dir:
                    os.makedirs(parent_dir, exist_ok=True)
                persistence_handler = FilePersistence(self.state_file_path)
            except Exception as e:
                logger.warning("Could not initialize FilePersistence at %s: %s", self.state_file_path, e)

        self.miner = TemplateMiner(persistence_handler=persistence_handler, config=config)

    @staticmethod
    def _parse_timestamp(ts_str: str) -> datetime:
        """Parse ISO8601 timestamp string with UTC/Z support. Raises ValueError if invalid."""
        clean_ts = ts_str.replace("Z", "+00:00")
        dt = datetime.fromisoformat(clean_ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt

    @staticmethod
    def _max_level(cur_level: Optional[str], new_level: str) -> str:
        """Return the highest severity log level seen."""
        if not cur_level:
            return new_level
        cur_weight = LEVEL_ORDER.get(cur_level.upper(), 0)
        new_weight = LEVEL_ORDER.get(new_level.upper(), 0)
        return new_level if new_weight > cur_weight else cur_level

    def parse_line(self, line: str) -> Optional[ParsedLog]:
        """Parse a single raw log line into a ParsedLog.
        
        Returns None and increments parse_errors on malformed lines. Never raises exceptions.
        """
        stripped = line.strip()
        if not stripped:
            return None

        m = LINE_REGEX.match(stripped)
        if not m:
            self.parse_errors += 1
            return None

        try:
            ts_str = m.group("ts")
            level = m.group("level").upper()
            service = m.group("service")
            msg = m.group("msg")

            ts = self._parse_timestamp(ts_str)

            # Extract HTTP fields if present
            method = None
            path = None
            status = None
            latency_ms = None

            http_match = HTTP_REGEX.match(msg)
            if http_match:
                method = http_match.group("method")
                path = http_match.group("path")
                status = int(http_match.group("status"))
                latency_ms = int(http_match.group("lat"))

            # Drain3 clustering
            result = self.miner.add_log_message(msg)
            template_id = int(result["cluster_id"])
            template_mined = result["template_mined"]
            is_new = (result["change_type"] == "cluster_created")

            # Update level hint
            self.template_level_hints[template_id] = self._max_level(
                self.template_level_hints.get(template_id), level
            )

            return ParsedLog(
                raw_line=stripped,
                ts=ts,
                level=level,
                service=service,
                message=msg,
                template_id=template_id,
                template=template_mined,
                is_new_template=is_new,
                method=method,
                path=path,
                status=status,
                latency_ms=latency_ms,
            )
        except Exception as e:
            logger.debug("Failed parsing log line '%s': %s", stripped, e)
            self.parse_errors += 1
            return None

    def get_level_hint(self, template_id: int) -> str:
        """Get the highest level hint recorded for a template cluster."""
        return self.template_level_hints.get(template_id, "INFO")
