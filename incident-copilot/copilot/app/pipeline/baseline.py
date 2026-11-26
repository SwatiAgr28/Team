# Phase 4: Per-template baseline tracking using Welford algorithm
from datetime import datetime, timezone
import logging
from typing import Dict, List, Optional
from app.db import execute, fetch_all

logger = logging.getLogger("copilot.baseline")


class WelfordAccumulator:
    """Computes online running mean and variance using Welford algorithm."""

    def __init__(self, template_id: int, mean: float = 0.0, m2: float = 0.0, n: int = 0):
        self.template_id = template_id
        self.mean = mean
        self.m2 = m2
        self.n = n

    def update(self, x: float):
        self.n += 1
        delta = x - self.mean
        self.mean += delta / self.n
        delta2 = x - self.mean
        self.m2 += delta * delta2

    @property
    def variance(self) -> float:
        return self.m2 / (self.n - 1) if self.n > 1 else 0.0

    @property
    def std(self) -> float:
        return self.variance ** 0.5


class BaselineTracker:
    """Maintains per-template baseline statistics from non-anomalous windows."""

    def __init__(self):
        self._baselines: Dict[int, WelfordAccumulator] = {}

    def load_from_db(self):
        """Load existing template baselines from PostgreSQL."""
        try:
            rows = fetch_all("SELECT template_id, mean_per_window, m2, n FROM template_baselines;")
            for row in rows:
                t_id, mean, m2, n = row
                self._baselines[t_id] = WelfordAccumulator(
                    template_id=t_id,
                    mean=float(mean or 0.0),
                    m2=float(m2 or 0.0),
                    n=int(n or 0),
                )
            logger.info("Loaded %d template baselines from database", len(self._baselines))
        except Exception as e:
            logger.warning("Could not load template baselines from DB: %s", e)

    def update_window(self, template_counts: Dict[int, int], known_template_ids: List[int], ts: Optional[datetime] = None):
        """Update Welford stats for all known templates for a non-anomalous window."""
        now_ts = ts or datetime.now(timezone.utc)
        all_ids = set(known_template_ids).union(template_counts.keys()).union(self._baselines.keys())

        records_to_save = []
        for t_id in all_ids:
            count = float(template_counts.get(t_id, 0))
            if t_id not in self._baselines:
                self._baselines[t_id] = WelfordAccumulator(template_id=t_id)
            acc = self._baselines[t_id]
            acc.update(count)
            records_to_save.append((t_id, acc.mean, acc.m2, acc.n, now_ts))

        # Batch upsert to database
        if records_to_save:
            sql = """
                INSERT INTO template_baselines (template_id, mean_per_window, m2, n, updated_at)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (template_id) DO UPDATE SET
                    mean_per_window = EXCLUDED.mean_per_window,
                    m2 = EXCLUDED.m2,
                    n = EXCLUDED.n,
                    updated_at = EXCLUDED.updated_at;
            """
            try:
                from app.db import get_pool
                pool = get_pool()
                with pool.connection() as conn:
                    with conn.cursor() as cur:
                        cur.executemany(sql, records_to_save)
                    conn.commit()
            except Exception as e:
                logger.error("Failed persisting template baselines: %s", e)

    def get_baseline(self, template_id: int) -> Optional[WelfordAccumulator]:
        return self._baselines.get(template_id)

    def reset(self):
        """Clear in-memory baselines."""
        self._baselines.clear()
