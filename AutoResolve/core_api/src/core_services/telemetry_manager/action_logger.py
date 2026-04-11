"""Telemetry tracking for physical AI actions and metrics."""
import json
from typing import Any

from src.core_services.anomaly_manager import get_pool
from src.core_services.telemetry_manager.identity_resolver import (
    verify_root_actor_presence,
)
from src.helpers import get_logger

logger = get_logger(__name__)

async def log_ai_intervention(
    action: str,
    description: str | None = None,
    anomaly_identifier: int | None = None,
    user_id: int | None = None,
    status: str = "completed",
    metadata: dict[str, Any] | None = None,
) -> int:
    pool = await get_pool()
    if user_id is None:
        user_id = await verify_root_actor_presence()

    async with pool.acquire() as conn:
        row = await conn.fetchrow("""
            INSERT INTO ai_actions (
                user_id, anomaly_identifier, action, description, status, metadata
            ) VALUES ($1, $2, $3, $4, $5, $6)
            RETURNING id
        """,
            user_id, anomaly_identifier, action, description, status,
            json.dumps(metadata) if metadata else None
        )
        return row["id"]

async def log_system_metric(
    metric_type: str,
    value: str,
    user_id: int | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    pool = await get_pool()
    if user_id is None:
        user_id = await verify_root_actor_presence()

    async with pool.acquire() as conn:
        await conn.execute("""
            INSERT INTO metrics (user_id, metric_type, value, metadata)
            VALUES ($1, $2, $3, $4)
        """,
            user_id, metric_type, value, json.dumps(metadata) if metadata else None
        )
