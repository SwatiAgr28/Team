#!/usr/bin/env python3
"""scripts/seed_demo.py — Pre-fills 15 minutes of realistic healthy history for Incident Copilot.

Seeds baseline window scores, telemetry metrics, DB activity, and templates so dashboards
and charts are immediately populated with healthy baseline data upon fresh startup.

Idempotency:
- Uses ON CONFLICT DO NOTHING on keyed tables (products, templates, template_baselines, window_scores).
- Checks timestamp ranges before inserting metrics and DB samples to prevent duplication on repeated runs.
- Preserves all existing user incidents, RCA analyses, and live records.
"""

from datetime import datetime, timedelta, timezone
import json
import os
import random
import sys
from typing import Optional
import psycopg

def get_db_url() -> str:
    """Resolve database URL for host or docker execution."""
    env_url = os.environ.get("DATABASE_URL")
    if env_url:
        return env_url
    # Try host port 5433 first, then standard 5432
    for url in [
        "postgresql://copilot:copilot@localhost:5433/copilot",
        "postgresql://copilot:copilot@db:5432/copilot",
        "postgresql://copilot:copilot@localhost:5432/copilot",
    ]:
        try:
            with psycopg.connect(url, connect_timeout=1) as conn:
                return url
        except Exception:
            continue
    return "postgresql://copilot:copilot@localhost:5433/copilot"


def seed_products(conn: psycopg.Connection) -> int:
    """Ensure products table has 50 sample items."""
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id SERIAL PRIMARY KEY,
                name TEXT NOT NULL,
                price INT NOT NULL
            );
        """)
        cur.execute("SELECT COUNT(*) FROM products;")
        count = cur.fetchone()[0]
        if count >= 50:
            return 0

        needed = [
            (f"Product {i}", 100 + (i * 15)) for i in range(count + 1, 51)
        ]
        if needed:
            cur.executemany("INSERT INTO products (name, price) VALUES (%s, %s);", needed)
            conn.commit()
            return len(needed)
        return 0


def seed_templates(conn: psycopg.Connection) -> int:
    """Seed stable Drain3 log templates and Welford running baselines."""
    templates_data = [
        (1, "GET /products <NUM> <MS> user=<NUM>", "INFO"),
        (2, "POST /checkout <STATUS> <MS> user=<NUM>", "INFO"),
        (3, "GET /products <NUM> <MS> user=<NUM>", "ERROR"),
        (4, "NullPointer in CheckoutHandler order_id=<NUM>", "ERROR"),
    ]
    inserted = 0
    with conn.cursor() as cur:
        for tid, tmpl, lvl in templates_data:
            cur.execute("""
                INSERT INTO templates (template_id, template, first_seen, last_seen, count, level_hint)
                VALUES (%s, %s, now() - INTERVAL '1 hour', now(), 500, %s)
                ON CONFLICT (template_id) DO NOTHING;
            """, (tid, tmpl, lvl))
            if cur.rowcount > 0:
                inserted += 1

        # Seed baselines
        baselines = [
            (1, 60.5, 125.0, 90),
            (2, 20.2, 42.0, 90),
        ]
        for tid, mean_val, m2_val, n_val in baselines:
            cur.execute("""
                INSERT INTO template_baselines (template_id, mean_per_window, m2, n, updated_at)
                VALUES (%s, %s, %s, %s, now())
                ON CONFLICT (template_id) DO NOTHING;
            """, (tid, mean_val, m2_val, n_val))
        conn.commit()
    return inserted


def seed_window_scores(conn: psycopg.Connection, minutes: int = 15) -> int:
    """Seed 10-second non-anomalous window scores for the past N minutes."""
    now = datetime.now(timezone.utc)
    # Align to 10-second boundary
    now_epoch = (int(now.timestamp()) // 10) * 10
    total_windows = (minutes * 60) // 10

    inserted = 0
    with conn.cursor() as cur:
        for i in range(total_windows, 0, -1):
            w_start_epoch = now_epoch - (i * 10)
            w_start = datetime.fromtimestamp(w_start_epoch, tz=timezone.utc)
            
            # Check if exists
            cur.execute("SELECT 1 FROM window_scores WHERE ts = %s;", (w_start,))
            if cur.fetchone():
                continue

            log_count = random.randint(75, 88)
            features = {
                f"b{idx}": 0.0 for idx in range(32)
            }
            features["b1"] = round(0.75 + random.uniform(-0.03, 0.03), 6)
            features["b2"] = round(1.0 - features["b1"], 6)
            features["volume"] = round(log_count / 200.0, 6)
            features["error_rate"] = 0.0
            features["warn_rate"] = 0.0
            features["http_5xx_rate"] = 0.0
            features["latency_p95"] = round(random.uniform(0.0003, 0.0006), 6)
            features["new_templates"] = 0.0
            features["distinct_templates"] = 0.1

            score = 0.0003
            hst_score = 0.0
            rule_score = 0.0
            threshold = 0.65
            is_anomaly = False
            warmup = False

            cur.execute("""
                INSERT INTO window_scores (
                    ts, hst_score, rule_score, score, threshold, is_anomaly,
                    warmup, features, log_count, error_count, new_templates
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (ts) DO NOTHING;
            """, (
                w_start, hst_score, rule_score, score, threshold, is_anomaly,
                warmup, json.dumps(features), log_count, 0, 0
            ))
            inserted += 1
        conn.commit()
    return inserted


def seed_metrics_samples(conn: psycopg.Connection, minutes: int = 15) -> int:
    """Seed 5-second interval metric samples for demo_app and copilot_host."""
    now = datetime.now(timezone.utc)
    now_epoch = (int(now.timestamp()) // 5) * 5
    total_samples = (minutes * 60) // 5

    inserted = 0
    with conn.cursor() as cur:
        for i in range(total_samples, 0, -1):
            sample_epoch = now_epoch - (i * 5)
            sample_ts = datetime.fromtimestamp(sample_epoch, tz=timezone.utc)

            # Check if sample exists for this ts
            cur.execute("SELECT 1 FROM metrics_samples WHERE ts = %s LIMIT 1;", (sample_ts,))
            if cur.fetchone():
                continue

            # 1. demo_app
            cpu_demo = round(random.uniform(1.0, 3.5), 1)
            mem_demo = round(random.uniform(39.0, 40.2), 1)
            rss_demo = round(random.uniform(62.0, 68.0), 1)
            tcp_demo = {"ESTABLISHED": random.randint(4, 8), "TIME_WAIT": random.randint(0, 2), "CLOSE_WAIT": 0}
            pool_demo = {"size": 5, "in_use": random.randint(0, 1), "waiting": 0}

            cur.execute("""
                INSERT INTO metrics_samples (
                    ts, source, cpu_pct, mem_pct, mem_rss_mb, threads, load1, tcp, pool, extra
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
            """, (
                sample_ts, "demo_app", cpu_demo, mem_demo, rss_demo, 8, 0.25,
                json.dumps(tcp_demo), json.dumps(pool_demo), json.dumps({})
            ))

            # 2. copilot_host
            cpu_host = round(random.uniform(2.0, 5.0), 1)
            mem_host = round(random.uniform(32.0, 36.0), 1)
            rss_host = round(random.uniform(120.0, 135.0), 1)

            cur.execute("""
                INSERT INTO metrics_samples (
                    ts, source, cpu_pct, mem_pct, mem_rss_mb, threads, load1, tcp, pool, extra
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
            """, (
                sample_ts, "copilot_host", cpu_host, mem_host, rss_host, 12, 0.35,
                json.dumps({}), json.dumps({}), json.dumps({})
            ))
            inserted += 2
        conn.commit()
    return inserted


def seed_db_samples(conn: psycopg.Connection, minutes: int = 15) -> int:
    """Seed 5-second interval PostgreSQL activity samples."""
    now = datetime.now(timezone.utc)
    now_epoch = (int(now.timestamp()) // 5) * 5
    total_samples = (minutes * 60) // 5

    inserted = 0
    with conn.cursor() as cur:
        for i in range(total_samples, 0, -1):
            sample_epoch = now_epoch - (i * 5)
            sample_ts = datetime.fromtimestamp(sample_epoch, tz=timezone.utc)

            cur.execute("SELECT 1 FROM db_samples WHERE ts = %s LIMIT 1;", (sample_ts,))
            if cur.fetchone():
                continue

            active = random.randint(0, 1)
            idle = 5 - active
            longest_q = round(random.uniform(0.001, 0.008), 4)
            samples_q = ["SELECT id, name, price FROM products LIMIT 10;"] if active > 0 else []

            cur.execute("""
                INSERT INTO db_samples (
                    ts, active, idle, idle_in_tx, waiting_locks, longest_query_s, sample_queries
                ) VALUES (%s, %s, %s, %s, %s, %s, %s);
            """, (
                sample_ts, active, idle, 0, 0, longest_q, json.dumps(samples_q)
            ))
            inserted += 1
        conn.commit()
    return inserted


def seed_all(minutes: int = 15) -> dict:
    """Run all idempotent seed steps and return counts of created items."""
    db_url = get_db_url()
    print(f"Connecting to database: {db_url.split('@')[-1] if '@' in db_url else db_url}")

    summary = {}
    with psycopg.connect(db_url) as conn:
        print(f"Seeding demo baseline data for past {minutes} minutes...")
        summary["products_seeded"] = seed_products(conn)
        summary["templates_seeded"] = seed_templates(conn)
        summary["window_scores_seeded"] = seed_window_scores(conn, minutes)
        summary["metrics_samples_seeded"] = seed_metrics_samples(conn, minutes)
        summary["db_samples_seeded"] = seed_db_samples(conn, minutes)

    print("\n--- Seed Execution Summary ---")
    for k, v in summary.items():
        print(f"  {k:28}: {v} records added")
    print("Seed complete. Idempotent check: re-running will insert 0 duplicate records.\n")
    return summary


if __name__ == "__main__":
    minutes = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 15
    seed_all(minutes)
