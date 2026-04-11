"""Schema builder for telemetry pipeline."""
from src.core_services.anomaly_manager import get_pool
from src.helpers import get_logger

logger = get_logger(__name__)

async def construct_telemetry_tables() -> None:
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id SERIAL PRIMARY KEY,
                firebase_uid VARCHAR(128) UNIQUE,
                name VARCHAR(100),
                email VARCHAR(255) NOT NULL UNIQUE,
                password_hash TEXT,
                role VARCHAR(20) NOT NULL DEFAULT 'member',
                llm_provider VARCHAR(20),
                llm_model VARCHAR(50),
                is_setup_complete BOOLEAN NOT NULL DEFAULT FALSE,
                setup_completed_at TIMESTAMPTZ,
                last_validation_at TIMESTAMPTZ,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                deleted_at TIMESTAMPTZ,
                stripe_customer_id TEXT UNIQUE,
                stripe_subscription_id TEXT UNIQUE,
                stripe_product_id TEXT,
                plan_name VARCHAR(50),
                subscription_status VARCHAR(20),
                account_tier VARCHAR(20) DEFAULT 'free',
                alerts_used INTEGER DEFAULT 0,
                alerts_limit INTEGER DEFAULT 3,
                billing_cycle_start TIMESTAMPTZ DEFAULT NOW(),
                last_payment_at TIMESTAMPTZ
            )
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS dashboard_incidents (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                title VARCHAR(255) NOT NULL,
                description TEXT,
                severity VARCHAR(20) NOT NULL,
                status VARCHAR(20) NOT NULL DEFAULT 'open',
                source VARCHAR(50) NOT NULL,
                source_id VARCHAR(255),
                assigned_to INTEGER REFERENCES users(id),
                resolved_by INTEGER REFERENCES users(id),
                resolved_at TIMESTAMPTZ,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                metadata TEXT
            )
        """)

        await conn.execute("CREATE INDEX IF NOT EXISTS idx_dashboard_incidents_status ON dashboard_incidents(status)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_dashboard_incidents_severity ON dashboard_incidents(severity)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_dashboard_incidents_created_at ON dashboard_incidents(created_at DESC)")

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS ai_actions (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                anomaly_identifier INTEGER REFERENCES dashboard_incidents(id),
                action VARCHAR(100) NOT NULL,
                description TEXT,
                status VARCHAR(20) NOT NULL DEFAULT 'completed',
                ai_agent VARCHAR(50) NOT NULL DEFAULT 'oncall-agent',
                approved_by INTEGER REFERENCES users(id),
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                metadata TEXT
            )
        """)

        await conn.execute("""
            CREATE TABLE IF NOT EXISTS metrics (
                id SERIAL PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(id),
                metric_type VARCHAR(50) NOT NULL,
                value TEXT NOT NULL,
                timestamp TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                metadata TEXT
            )
        """)

        logger.info("Telemetry foundation structures constructed")
