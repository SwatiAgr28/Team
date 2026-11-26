# Phase 8: Logs and Templates REST endpoints: search, filtering, Drain3 templates
from datetime import datetime
from typing import Any, List, Optional

from fastapi import APIRouter, Query

from app.api.schemas import LogItem, LogSearchResponse, TemplateItem, TemplateListResponse
from app.db import fetch_all, fetch_one

router = APIRouter(tags=["logs"])


@router.get("/logs", response_model=LogSearchResponse)
async def search_logs(
    level: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    template_id: Optional[int] = Query(default=None),
    from_ts: Optional[str] = Query(default=None, alias="from"),
    to_ts: Optional[str] = Query(default=None, alias="to"),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    """Search and filter ingested logs by level, message query, template ID, or time range."""
    where_clauses = []
    params: List[Any] = []

    if level:
        where_clauses.append("level = %s")
        params.append(level.upper())

    if q:
        where_clauses.append("message ILIKE %s")
        params.append(f"%{q}%")

    if template_id is not None:
        where_clauses.append("template_id = %s")
        params.append(template_id)

    if from_ts:
        where_clauses.append("ts >= %s")
        params.append(from_ts)

    if to_ts:
        where_clauses.append("ts <= %s")
        params.append(to_ts)

    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    count_sql = f"SELECT count(*) FROM logs {where_sql};"
    total_row = fetch_one(count_sql, tuple(params))
    total = int(total_row[0]) if total_row else 0

    select_sql = f"""
        SELECT id, ts, level, service, message, template_id, method, path, status, latency_ms
        FROM logs
        {where_sql}
        ORDER BY ts DESC
        LIMIT %s OFFSET %s;
    """
    rows = fetch_all(select_sql, tuple(params + [limit, offset]))

    items = [
        LogItem(
            id=r[0],
            ts=r[1].isoformat() if r[1] else "",
            level=str(r[2]),
            service=str(r[3]),
            message=str(r[4]),
            template_id=int(r[5]),
            method=r[6],
            path=r[7],
            status=r[8],
            latency_ms=r[9],
        )
        for r in rows
    ]

    return LogSearchResponse(total=total, limit=limit, offset=offset, items=items)


@router.get("/templates", response_model=TemplateListResponse)
async def list_templates(
    limit: int = Query(default=50, ge=1, le=200),
    sort: str = Query(default="count", pattern="^(count|recent|new)$"),
):
    """Retrieve Drain3 log templates with occurrence counts, level hints, and new indicators."""
    total_row = fetch_one("SELECT count(*) FROM templates;")
    total = int(total_row[0]) if total_row else 0

    order_clause = "count DESC, template_id ASC"
    if sort == "recent":
        order_clause = "last_seen DESC, count DESC"
    elif sort == "new":
        order_clause = "(first_seen >= now() - interval '15 minutes') DESC, first_seen DESC"

    sql = f"""
        SELECT template_id AS id, template, count, first_seen, last_seen, level_hint,
               (first_seen >= now() - interval '15 minutes') AS is_new
        FROM templates
        ORDER BY {order_clause}
        LIMIT %s;
    """
    rows = fetch_all(sql, (limit,))

    items = [
        TemplateItem(
            id=r[0],
            template=str(r[1]),
            count=int(r[2]),
            first_seen=r[3].isoformat() if r[3] else "",
            last_seen=r[4].isoformat() if r[4] else "",
            level_hint=str(r[5] or "INFO"),
            is_new=bool(r[6]),
        )
        for r in rows
    ]

    return TemplateListResponse(total=total, items=items)
