"""Dashboard API endpoints — real data from incidents DB."""

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from src.core_services.anomaly_manager import get_pool
from src.helpers import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/dashboard", tags=["dashboard"])


# ── Helpers ───────────────────────────────────────────────────────────────────

async def _get_metrics() -> dict[str, Any]:
    """Compute dashboard metrics from the incidents table."""
    pool = await get_pool()
    now = datetime.now(UTC)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday_start = today_start - timedelta(days=1)

    async with pool.acquire() as conn:
        active = await conn.fetchval(
            "SELECT COUNT(*) FROM incidents WHERE status NOT IN ('resolved')"
        )
        resolved_today = await conn.fetchval(
            "SELECT COUNT(*) FROM incidents WHERE status = 'resolved' AND resolved_at >= $1",
            today_start,
        )
        resolved_yesterday = await conn.fetchval(
            "SELECT COUNT(*) FROM incidents WHERE status = 'resolved'"
            " AND resolved_at >= $1 AND resolved_at < $2",
            yesterday_start, today_start,
        )
        # Average resolution time (minutes) for incidents resolved in last 7 days
        avg_minutes = await conn.fetchval(
            """
            SELECT AVG(EXTRACT(EPOCH FROM (resolved_at - created_at)) / 60)
            FROM incidents
            WHERE status = 'resolved'
              AND resolved_at IS NOT NULL
              AND resolved_at >= $1
            """,
            now - timedelta(days=7),
        )
        total = await conn.fetchval("SELECT COUNT(*) FROM incidents")

    # Resolved-today change % vs yesterday
    if resolved_yesterday and resolved_yesterday > 0:
        change = round(((resolved_today - resolved_yesterday) / resolved_yesterday) * 100, 1)
    elif resolved_today > 0:
        change = 100.0
    else:
        change = 0.0

    # Health score: 100 minus penalty for active incidents relative to total
    if total and total > 0:
        active_ratio = active / total
        health = round(max(0, 100 - active_ratio * 100), 1)
    else:
        health = 100.0

    avg_str = f"{round(avg_minutes, 1)} min" if avg_minutes else "N/A"

    return {
        "activeIncidents": int(active or 0),
        "resolvedToday": int(resolved_today or 0),
        "resolvedTodayChange": change,
        "avgResponseTime": avg_str,
        "healthScore": health,
        "aiAgentStatus": "online",
    }


async def _get_recent_incidents(limit: int) -> list[dict[str, Any]]:
    """Fetch recent incidents from the DB."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT id, title, severity, status, created_at
            FROM incidents
            ORDER BY created_at DESC
            LIMIT $1
            """,
            limit,
        )
    return [
        {
            "id": row["id"],
            "title": row["title"],
            "severity": row["severity"],
            "status": row["status"],
            "createdAt": row["created_at"].isoformat() if row["created_at"] else None,
        }
        for row in rows
    ]


async def _get_recent_ai_actions(limit: int) -> list[dict[str, Any]]:
    """Extract recent AI actions from incidents' actions_taken JSONB column."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT i.id AS incident_id,
                   i.title AS incident_title,
                   action->>'action_type' AS action_type,
                   action->>'timestamp'   AS ts,
                   action->>'result'      AS result
            FROM incidents i,
                 jsonb_array_elements(
                     CASE jsonb_typeof(i.actions_taken)
                         WHEN 'array' THEN i.actions_taken
                         ELSE '[]'::jsonb
                     END
                 ) AS action
            WHERE jsonb_array_length(
                CASE jsonb_typeof(i.actions_taken)
                    WHEN 'array' THEN i.actions_taken
                    ELSE '[]'::jsonb
                END
            ) > 0
            ORDER BY (action->>'timestamp') DESC NULLS LAST
            LIMIT $1
            """,
            limit,
        )

    results = []
    for i, row in enumerate(rows):
        results.append({
            "id": i + 1,
            "action": row["action_type"] or "ai_action",
            "description": f"{(row['action_type'] or 'action').replace('_', ' ').title()} on {row['incident_title']}",
            "createdAt": row["ts"] or datetime.now(UTC).isoformat(),
        })
    return results


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("/metrics")
async def get_legacy_metrics() -> dict[str, Any]:
    """Get dashboard metrics (used by frontend)."""
    try:
        return await _get_metrics()
    except Exception as e:
        logger.error(f"Error fetching dashboard metrics: {e}")
        return {
            "activeIncidents": 0,
            "resolvedToday": 0,
            "resolvedTodayChange": 0,
            "avgResponseTime": "N/A",
            "healthScore": 100,
            "aiAgentStatus": "online",
        }


@router.get("/incidents")
async def get_legacy_incidents(
    limit: int = Query(5, ge=1, le=100)
) -> list[dict[str, Any]]:
    """Get recent incidents (used by frontend dashboard)."""
    try:
        return await _get_recent_incidents(limit)
    except Exception as e:
        logger.error(f"Error fetching recent incidents: {e}")
        return []


@router.get("/ai-actions")
async def get_legacy_ai_actions(
    limit: int = Query(5, ge=1, le=100)
) -> list[dict[str, Any]]:
    """Get recent AI actions from incident records."""
    try:
        return await _get_recent_ai_actions(limit)
    except Exception as e:
        logger.error(f"Error fetching AI actions: {e}")
        return []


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
            severity_rows = await conn.fetch(
                "SELECT severity, COUNT(*) AS cnt FROM incidents GROUP BY severity"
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
