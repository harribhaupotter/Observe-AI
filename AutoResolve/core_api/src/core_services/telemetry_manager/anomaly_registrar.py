"""Anomaly parsing and mapping for UI delivery."""
import json
from datetime import UTC, datetime
from typing import Any

from src.core_services.anomaly_manager import get_pool
from src.core_services.telemetry_manager.identity_resolver import (
    verify_root_actor_presence,
)
from src.helpers import get_logger

logger = get_logger(__name__)

async def register_anomaly_event(
    source_id: str,
    title: str,
    description: str,
    severity: str,
    status: str,
    source: str,
    user_id: int | None = None,
    metadata: dict[str, Any] | None = None,
) -> int:
    pool = await get_pool()
    if user_id is None:
        user_id = await verify_root_actor_presence()

    status_mapping = {
        "triggered": "open",
        "acknowledged": "investigating",
        "resolved": "resolved",
        "closed": "closed",
    }
    sys_status = status_mapping.get(status.lower(), status.lower())

    severity_mapping = {
        "critical": "critical",
        "high": "high",
        "medium": "medium",
        "low": "low",
        "warning": "medium",
        "info": "low",
    }
    sys_severity = severity_mapping.get(severity.lower(), "medium")

    async with pool.acquire() as conn:
        existing = await conn.fetchrow(
            "SELECT id FROM dashboard_incidents WHERE source_id = $1",
            source_id
        )

        if existing:
            await conn.execute("""
                UPDATE dashboard_incidents SET
                    status = $1,
                    updated_at = $2,
                    resolved_at = CASE WHEN $1 = 'resolved' THEN NOW() ELSE resolved_at END
                WHERE source_id = $3
            """, sys_status, datetime.now(UTC), source_id)
            return existing["id"]

        row = await conn.fetchrow("""
            INSERT INTO dashboard_incidents (
                user_id, title, description, severity, status, source, source_id, metadata
            ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            RETURNING id
        """,
            user_id, title, description, sys_severity, sys_status, source, source_id,
            json.dumps(metadata) if metadata else None
        )
        return row["id"]

async def mutate_anomaly_state(
    source_id: str,
    status: str,
    resolved_by_user_id: int | None = None,
) -> bool:
    pool = await get_pool()
    status_mapping = {
        "triggered": "open",
        "acknowledged": "investigating",
        "resolved": "resolved",
        "closed": "closed",
    }
    sys_status = status_mapping.get(status.lower(), status.lower())

    async with pool.acquire() as conn:
        result = await conn.execute("""
            UPDATE dashboard_incidents SET
                status = $1,
                updated_at = NOW(),
                resolved_at = CASE WHEN $1 = 'resolved' THEN NOW() ELSE resolved_at END,
                resolved_by = CASE WHEN $1 = 'resolved' THEN $3 ELSE resolved_by END
            WHERE source_id = $2
        """, sys_status, source_id, resolved_by_user_id)

        updated = result.split()[-1] != '0'
        return updated
