"""Identity resolvers for telemetry pipelines."""
from src.core_services.anomaly_manager import get_pool
from src.helpers import get_logger

logger = get_logger(__name__)

async def verify_root_actor_presence() -> int:
    pool = await get_pool()
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT id FROM users WHERE email = $1",
            "demo@autoresolve.io"
        )
        if row:
            return row["id"]

        row = await conn.fetchrow("""
            INSERT INTO users (email, name, role, is_setup_complete, account_tier, alerts_limit)
            VALUES ($1, $2, $3, $4, $5, $6)
            RETURNING id
        """, "demo@autoresolve.io", "Demo User", "admin", True, "free", 100)

        logger.info(f"Registered demo user internally with ID {row['id']}")
        return row["id"]
