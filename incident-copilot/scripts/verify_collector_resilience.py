import os
import shutil
import tempfile
import time
from datetime import datetime

from app.models import ParsedLog
from app.pipeline.collector import LogCollector
from app.pipeline.parser import LogParser


def run_resilience_tests():
    print("=" * 70)
    print("SECTION 8.1 COLLECTOR FILE-HANDLING RESILIENCE VERIFICATION")
    print("=" * 70)

    test_dir = tempfile.mkdtemp(prefix="collector_resilience_")
    log_file = os.path.join(test_dir, "test_app.log")
    changes_file = os.path.join(test_dir, "test_changes.log")
    parsed_lines = []

    def on_parsed(log: ParsedLog):
        parsed_lines.append(log)

    parser = LogParser(state_file_path=None)
    collector = LogCollector(
        log_file=log_file,
        changes_file=changes_file,
        parser=parser,
        batch_size=5,
        ingest_from_start=True,
        on_log_parsed=on_parsed,
    )

    try:
        # TEST 1: File does not yet exist (retry logic)
        print("\n1. TESTING RETRY WHEN LOG FILE DOES NOT YET EXIST:")
        assert not os.path.exists(log_file)
        collector.start()
        print("   Collector started with non-existent log file.")
        time.sleep(1.5)
        print("   Collector gracefully waiting/polling...")
        
        # Now create the file and append initial line
        with open(log_file, "w", encoding="utf-8") as f:
            f.write("2026-11-14T10:00:01.000Z INFO shop GET /products 200 12ms user=1\n")
            f.flush()
        
        time.sleep(1.2)
        print(f"   Created file. Lines seen: {collector.lines_seen}, Parsed count: {len(parsed_lines)}")
        assert collector.lines_seen == 1
        assert len(parsed_lines) == 1
        assert parsed_lines[0].message == "GET /products 200 12ms user=1"
        print("   -> PASS: Collector cleanly detected new file creation and ingested line.")

        # TEST 2: Incomplete-line buffering (complete lines only)
        print("\n2. TESTING INCOMPLETE-LINE BUFFERING (complete lines only):")
        with open(log_file, "a", encoding="utf-8") as f:
            # Write fragment without trailing newline
            f.write("2026-11-14T10:00:02.000Z INFO shop POST /checkout 200 15ms user=2")
            f.flush()
        
        time.sleep(1.2)
        print(f"   Wrote incomplete line (no trailing newline). Lines seen: {collector.lines_seen}")
        assert collector.lines_seen == 1  # Should NOT have processed incomplete line yet

        with open(log_file, "a", encoding="utf-8") as f:
            # Complete the line with newline
            f.write("\n")
            f.flush()

        time.sleep(1.2)
        print(f"   Completed line with newline. Lines seen: {collector.lines_seen}")
        assert collector.lines_seen == 2
        assert parsed_lines[-1].message == "POST /checkout 200 15ms user=2"
        print("   -> PASS: Incomplete fragment was held in buffer and only ingested when newline arrived.")

        # TEST 3: File truncation
        print("\n3. TESTING FILE TRUNCATION DETECTION:")
        with open(log_file, "w", encoding="utf-8") as f:
            f.truncate(0)
            f.write("2026-11-14T10:00:03.000Z WARNING shop worker threads busy-looping\n")
            f.flush()

        time.sleep(1.2)
        print(f"   Truncated file and wrote new message. Lines seen: {collector.lines_seen}")
        assert collector.lines_seen == 3
        assert parsed_lines[-1].message == "worker threads busy-looping"
        print("   -> PASS: Truncation detected, seek reset to 0, new line read correctly.")

        # TEST 4: Inode-based rotation
        print("\n4. TESTING INODE-BASED ROTATION:")
        old_ino = os.stat(log_file).st_ino
        rotated_path = log_file + ".1"
        os.rename(log_file, rotated_path)

        # Create new file with same name (different inode)
        with open(log_file, "w", encoding="utf-8") as f:
            f.write("2026-11-14T10:00:04.000Z ERROR shop db error: PoolTimeout\n")
            f.flush()

        new_ino = os.stat(log_file).st_ino
        print(f"   Rotated file: Old inode {old_ino} -> New inode {new_ino}")
        assert old_ino != new_ino

        time.sleep(1.5)
        print(f"   Lines seen after rotation: {collector.lines_seen}")
        assert collector.lines_seen == 4
        assert parsed_lines[-1].message == "db error: PoolTimeout"
        print("   -> PASS: Inode rotation detected, collector seamlessly reopened new file.")

        # TEST 5: Parser error counting without crashing
        print("\n5. TESTING PARSER ERROR COUNTING WITHOUT CRASHING:")
        with open(log_file, "a", encoding="utf-8") as f:
            f.write("GARBAGE LINE THAT DOES NOT MATCH LOG REGEX\n")
            f.write("2026-11-14T10:00:05.000Z INFO shop GET /products 200 10ms user=3\n")
            f.flush()

        time.sleep(1.2)
        stats = collector.get_stats()
        print(f"   Lines seen: {stats.lines_seen}, Parse errors: {stats.parse_errors}, Collector running: {stats.running}")
        assert stats.lines_seen == 6
        assert stats.parse_errors >= 1
        assert stats.running is True
        assert parsed_lines[-1].message == "GET /products 200 10ms user=3"
        print("   -> PASS: Malformed line incremented parse_errors, did not crash, subsequent line parsed.")

        print("\n" + "=" * 70)
        print("ALL SECTION 8.1 RESILIENCE CHECKS PASSED SUCCESSFULLY")
        print("=" * 70)

    finally:
        collector.stop()
        shutil.rmtree(test_dir, ignore_errors=True)


if __name__ == "__main__":
    run_resilience_tests()
