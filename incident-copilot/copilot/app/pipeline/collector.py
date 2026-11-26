# Phase 3: File tailers, rotation-safe log and changes collectors
from datetime import datetime, timezone
import logging
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from app.config import CHANGES_FILE, INGEST_FROM_START, LOG_FILE
from app.db import batch_insert_logs, batch_upsert_templates, increment_counter, insert_change
from app.events import publish
from app.models import CollectorStats, ParsedLog
from app.pipeline.parser import LogParser

logger = logging.getLogger("copilot.collector")


class LogCollector:
    """Rotation-safe and truncation-safe log and change file tailer."""

    def __init__(
        self,
        log_file: str = LOG_FILE,
        changes_file: str = CHANGES_FILE,
        parser: Optional[LogParser] = None,
        batch_size: int = 50,
        ingest_from_start: bool = INGEST_FROM_START,
        on_log_parsed: Optional[Callable[[ParsedLog], None]] = None,
    ):
        self.log_file = log_file
        self.changes_file = changes_file
        self.parser = parser or LogParser()
        self.batch_size = batch_size
        self.ingest_from_start = ingest_from_start
        self.on_log_parsed = on_log_parsed

        self.running = False
        self.lines_seen: int = 0
        self.last_line_ts: Optional[datetime] = None
        self.lag_seconds: float = 0.0
        self._lock = threading.Lock()

        self._log_thread: Optional[threading.Thread] = None
        self._changes_thread: Optional[threading.Thread] = None

    def start(self):
        """Start log and changes tailing threads."""
        if self.running:
            return
        self.running = True

        self._log_thread = threading.Thread(
            target=self._tail_log_file,
            daemon=True,
            name="copilot-log-tailer",
        )
        self._changes_thread = threading.Thread(
            target=self._tail_changes_file,
            daemon=True,
            name="copilot-changes-tailer",
        )

        self._log_thread.start()
        self._changes_thread.start()
        logger.info(
            "Log collector started (log_file=%s, changes_file=%s, ingest_from_start=%s)",
            self.log_file,
            self.changes_file,
            self.ingest_from_start,
        )

    def stop(self):
        """Signal tailers to stop and wait for threads to exit."""
        self.running = False
        if self._log_thread and self._log_thread.is_alive():
            self._log_thread.join(timeout=2.0)
        if self._changes_thread and self._changes_thread.is_alive():
            self._changes_thread.join(timeout=2.0)
        logger.info("Log collector stopped")

    def get_stats(self) -> CollectorStats:
        """Return real-time collector operational statistics."""
        with self._lock:
            # Recompute lag based on wall-clock time
            lag = 0.0
            if self.last_line_ts:
                now_utc = datetime.now(timezone.utc)
                lag = max(0.0, round((now_utc - self.last_line_ts).total_seconds(), 2))

            return CollectorStats(
                lines_seen=self.lines_seen,
                last_line_ts=self.last_line_ts,
                lag_seconds=lag,
                parse_errors=self.parser.parse_errors,
                running=self.running,
                log_file=self.log_file,
                changes_file=self.changes_file,
            )

    def _flush_batch(self, logs_batch: List[Dict[str, Any]], templates_batch: Dict[int, Dict[str, Any]]):
        """Persist accumulated batch to the database."""
        if not logs_batch:
            return

        try:
            batch_insert_logs(logs_batch)
            batch_upsert_templates(templates_batch)
            increment_counter("logs_processed", len(logs_batch))
        except Exception as e:
            logger.error("Failed flushing log batch to database: %s", e)
        finally:
            logs_batch.clear()
            templates_batch.clear()

    def _tail_log_file(self):
        """Continuously tail LOG_FILE with inode-tracking and truncation detection."""
        is_first_open = True
        current_ino: Optional[int] = None
        f: Optional[Any] = None
        incomplete_line: str = ""
        logs_batch: List[Dict[str, Any]] = []
        templates_batch: Dict[int, Dict[str, Any]] = {}

        while self.running:
            # Handle file not existing yet
            if not os.path.exists(self.log_file):
                time.sleep(1.0)
                continue

            try:
                stat = os.stat(self.log_file)
            except Exception:
                time.sleep(0.5)
                continue

            # Handle open, rotation, or truncation
            if f is None or stat.st_ino != current_ino:
                if f:
                    try:
                        # Read any final bytes from the rotated file before closing
                        rem = f.read()
                        if rem:
                            content = incomplete_line + rem
                            lines = content.split("\n")
                            complete = lines[:-1] if not content.endswith("\n") else lines[:-1]
                            for raw_line in complete:
                                if raw_line.strip():
                                    with self._lock:
                                        self.lines_seen += 1
                                    p = self.parser.parse_line(raw_line)
                                    if p:
                                        with self._lock:
                                            self.last_line_ts = p.ts
                                        logs_batch.append({
                                            "ts": p.ts, "level": p.level, "service": p.service,
                                            "message": p.message, "template_id": p.template_id,
                                            "method": p.method, "path": p.path,
                                            "status": p.status, "latency_ms": p.latency_ms,
                                        })
                    except Exception:
                        pass
                    try:
                        f.close()
                    except Exception:
                        pass
                    incomplete_line = ""

                try:
                    f = open(self.log_file, "r", encoding="utf-8", errors="replace")
                    current_ino = stat.st_ino
                    if is_first_open and not self.ingest_from_start:
                        f.seek(0, os.SEEK_END)
                    is_first_open = False
                except Exception as e:
                    logger.debug("Could not open log file %s: %s", self.log_file, e)
                    time.sleep(1.0)
                    continue

            # Detect truncation (file size smaller than current offset)
            try:
                if f.tell() > stat.st_size:
                    f.seek(0, os.SEEK_SET)
                    incomplete_line = ""
            except Exception:
                pass

            # Read available chunks
            try:
                chunk = f.read(65536)
            except Exception as e:
                logger.debug("Read error on log file: %s", e)
                chunk = ""

            if not chunk:
                # Flush any pending batch when input stream pauses
                if logs_batch:
                    self._flush_batch(logs_batch, templates_batch)
                time.sleep(0.5)
                continue

            # Combine with any previous incomplete fragment
            content = incomplete_line + chunk
            lines = content.split("\n")

            if content.endswith("\n"):
                complete_lines = lines[:-1]
                incomplete_line = ""
            else:
                complete_lines = lines[:-1]
                incomplete_line = lines[-1]

            for raw_line in complete_lines:
                if not raw_line.strip():
                    continue

                with self._lock:
                    self.lines_seen += 1

                parsed: Optional[ParsedLog] = self.parser.parse_line(raw_line)
                if parsed:
                    with self._lock:
                        self.last_line_ts = parsed.ts

                    # Accumulate log for batch insert
                    logs_batch.append({
                        "ts": parsed.ts,
                        "level": parsed.level,
                        "service": parsed.service,
                        "message": parsed.message,
                        "template_id": parsed.template_id,
                        "method": parsed.method,
                        "path": parsed.path,
                        "status": parsed.status,
                        "latency_ms": parsed.latency_ms,
                    })

                    # Accumulate template stats
                    t_id = parsed.template_id
                    level_hint = self.parser.get_level_hint(t_id)
                    if t_id not in templates_batch:
                        templates_batch[t_id] = {
                            "template_id": t_id,
                            "template": parsed.template,
                            "first_seen": parsed.ts,
                            "last_seen": parsed.ts,
                            "count": 1,
                            "level_hint": level_hint,
                        }
                    else:
                        templates_batch[t_id]["last_seen"] = parsed.ts
                        templates_batch[t_id]["count"] += 1
                        templates_batch[t_id]["level_hint"] = level_hint

                    # Notify windower or downstream pipeline
                    if self.on_log_parsed:
                        try:
                            self.on_log_parsed(parsed)
                        except Exception as e:
                            logger.error("Error in on_log_parsed callback: %s", e)

                if len(logs_batch) >= self.batch_size:
                    self._flush_batch(logs_batch, templates_batch)

        # Final cleanup
        if logs_batch:
            self._flush_batch(logs_batch, templates_batch)
        if f:
            try:
                f.close()
            except Exception:
                pass

    def _tail_changes_file(self):
        """Continuously tail CHANGES_FILE, inserting records and publishing change events."""
        is_first_open = True
        current_ino: Optional[int] = None
        f: Optional[Any] = None
        incomplete_line: str = ""

        while self.running:
            if not os.path.exists(self.changes_file):
                time.sleep(1.0)
                continue

            try:
                stat = os.stat(self.changes_file)
            except Exception:
                time.sleep(0.5)
                continue

            if f is None or stat.st_ino != current_ino:
                if f:
                    try:
                        f.close()
                    except Exception:
                        pass
                try:
                    f = open(self.changes_file, "r", encoding="utf-8", errors="replace")
                    current_ino = stat.st_ino
                    is_first_open = False
                except Exception as e:
                    logger.debug("Could not open changes file %s: %s", self.changes_file, e)
                    time.sleep(1.0)
                    continue

            try:
                chunk = f.read(16384)
            except Exception as e:
                logger.debug("Read error on changes file: %s", e)
                chunk = ""

            if not chunk:
                time.sleep(0.5)
                continue

            content = incomplete_line + chunk
            lines = content.split("\n")

            if content.endswith("\n"):
                complete_lines = lines[:-1]
                incomplete_line = ""
            else:
                complete_lines = lines[:-1]
                incomplete_line = lines[-1]

            for raw_line in complete_lines:
                stripped = raw_line.strip()
                if not stripped:
                    continue

                parts = stripped.split(" ", 1)
                if len(parts) == 2:
                    ts = LogParser._parse_timestamp(parts[0])
                    text = parts[1]
                else:
                    ts = datetime.now(timezone.utc)
                    text = stripped

                try:
                    inserted = insert_change(ts, text)
                    if inserted:
                        publish("change", {"ts": ts.isoformat(), "text": text})
                        logger.info("Ingested change: %s (%s)", text, ts)
                    else:
                        logger.debug("Skipped duplicate change: %s (%s)", text, ts)
                except Exception as e:
                    logger.error("Failed to insert change into database: %s", e)

        if f:
            try:
                f.close()
            except Exception:
                pass
