"""Dashboard API endpoints — real data from incidents DB."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from src.core_services.anomaly_manager import get_pool
from src.helpers import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/dashboard", tags=["dashboard"])


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("/stats")
async def get_dashboard_stats() -> dict[str, Any]:
    """Aggregate dashboard statistics."""
    try:
        pool = await get_pool()
        now = datetime.now(UTC)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        async with pool.acquire() as conn:
            total = await conn.fetchval("SELECT COUNT(*) FROM incidents") or 0
            active = await conn.fetchval(
                "SELECT COUNT(*) FROM incidents WHERE status NOT IN ('resolved')"
            ) or 0
            resolved_today = await conn.fetchval(
                "SELECT COUNT(*) FROM incidents WHERE status = 'resolved' AND resolved_at >= $1",
                today_start,
            ) or 0
            avg_minutes = await conn.fetchval(
                """
                SELECT AVG(EXTRACT(EPOCH FROM (resolved_at - created_at)) / 60)
                FROM incidents
                WHERE status = 'resolved' AND resolved_at IS NOT NULL
                """
            )
            # Open incidents only: this feeds the "open by severity" breakdown.
            severity_rows = await conn.fetch(
                "SELECT severity, COUNT(*) AS cnt FROM incidents WHERE status <> 'resolved' GROUP BY severity"
            )

        by_severity = {row["severity"]: int(row["cnt"]) for row in severity_rows}

        return {
            "incidents_total": int(total),
            "incidents_active": int(active),
            "incidents_resolved_today": int(resolved_today),
            "avg_resolution_time_minutes": round(avg_minutes, 1) if avg_minutes else None,
            "by_severity": by_severity,
            "health_score": round(max(0, 100 - (active / total * 100)), 1) if total > 0 else 100.0,
        }
    except Exception as e:
        logger.error(f"Error fetching dashboard stats: {e}")
        return {}


@router.get("/severity-distribution")
async def get_severity_distribution() -> JSONResponse:
    """Incident distribution by severity from real data."""
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT severity, COUNT(*) AS cnt FROM incidents GROUP BY severity"
            )
        total = sum(int(r["cnt"]) for r in rows)
        distribution = [
            {
                "severity": r["severity"],
                "count": int(r["cnt"]),
                "percentage": round(int(r["cnt"]) / total * 100, 1) if total > 0 else 0,
            }
            for r in rows
        ]
        return JSONResponse(content={"distribution": distribution, "total": total})
    except Exception as e:
        logger.error(f"Error fetching severity distribution: {e}")
        return JSONResponse(content={"distribution": [], "total": 0})


@router.get("/activity-feed")
async def get_activity_feed(
    limit: int = Query(20, ge=1, le=100)
) -> JSONResponse:
    """Recent activity from incident timeline events."""
    try:
        pool = await get_pool()
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                """
                SELECT i.id, i.title, i.severity,
                       event->>'event'       AS event_type,
                       event->>'description' AS description,
                       event->>'timestamp'   AS ts,
                       event->>'user'        AS actor
                FROM incidents i,
                     jsonb_array_elements(
                         CASE jsonb_typeof(i.timeline)
                             WHEN 'array' THEN i.timeline
                             ELSE '[]'::jsonb
                         END
                     ) AS event
                ORDER BY (event->>'timestamp') DESC NULLS LAST
                LIMIT $1
                """,
                limit,
            )

        activities = [
            {
                "id": f"activity-{i}",
                "incident_id": str(row["id"]),
                "incident_title": row["title"],
                "timestamp": row["ts"] or datetime.now(UTC).isoformat(),
                "type": row["event_type"] or "unknown",
                "message": row["description"] or row["title"],
                "severity": row["severity"],
                "user": row["actor"] or "system",
            }
            for i, row in enumerate(rows)
        ]
        return JSONResponse(content={"activities": activities, "total": len(activities)})
    except Exception as e:
        logger.error(f"Error fetching activity feed: {e}")
        return JSONResponse(content={"activities": [], "total": 0})
