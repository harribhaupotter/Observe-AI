"""AutoResolve API server.

Incidents arrive at ``POST /api/v1/incidents/`` (from Prometheus/Alertmanager
webhooks, scripts or the dashboard). High and critical incidents are analysed
by Gemini against live Kubernetes and Prometheus data; fixes are applied
automatically only in YOLO mode (see ``src/endpoints/routers/agent.py``).
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.endpoints.demo import DemoDataMiddleware
from src.endpoints.routers import (
    agent_logs_router,
    agent_router,
    analytics_router,
    dashboard_router,
    incidents_router,
    integrations_router,
    monitoring_router,
    security_router,
    settings_router,
)
from src.helpers import get_logger, setup_logging
from src.settings import load_runtime_settings

config = load_runtime_settings()
setup_logging(level=config.log_level)
logger = get_logger(__name__)

VERSION = "0.2.0"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Open the database pool and create tables on startup; close it on shutdown."""
    if config.postgres_url or config.database_url:
        try:
            from src.core_services.agent_settings_service import init_agent_settings_table
            from src.core_services.anomaly_manager import get_pool

            await get_pool()
            await init_agent_settings_table()
            logger.info("Database ready")
        except Exception as e:
            logger.error(f"Database initialisation failed: {e}")
    else:
        logger.warning("POSTGRES_URL not set: incidents cannot be stored")

    yield

    try:
        from src.core_services.anomaly_manager import close_pool

        await close_pool()
    except Exception as e:
        logger.error(f"Error closing database pool: {e}")


app = FastAPI(
    title="AutoResolve API",
    description="AI incident response for Kubernetes: Gemini analysis, live cluster context, "
    "and human-approved or YOLO-mode remediation.",
    version=VERSION,
    lifespan=lifespan,
    redirect_slashes=False,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in config.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Data-Source"],
)
app.add_middleware(DemoDataMiddleware)


@app.get("/")
async def root() -> dict:
    return {
        "service": "AutoResolve API",
        "version": VERSION,
        "status": "healthy",
        "features": {"kubernetes_integration": config.k8s_enabled},
    }


@app.get("/health")
async def health_check() -> dict:
    """Liveness plus a database check."""
    health: dict = {"status": "healthy", "checks": {"api": "ok", "config": "ok"}}
    try:
        from src.core_services.anomaly_manager import check_database_health

        db = await check_database_health()
        health["checks"]["database"] = db["status"]
        if db.get("connected"):
            health["checks"]["incident_count"] = db.get("incident_count", 0)
        elif db.get("error"):
            health["checks"]["database_error"] = db["error"]
            health["status"] = "degraded"
    except Exception as e:
        health["checks"]["database"] = f"error: {e}"
        health["status"] = "degraded"
    return health


@app.get("/metrics")
async def prometheus_metrics():
    """Prometheus metrics for the API itself."""
    from src.telemetry import get_metrics

    return get_metrics()


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error(f"Unhandled exception on {request.method} {request.url.path}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "error": "Internal server error",
            "message": str(exc) if config.log_level == "DEBUG" else "An error occurred processing your request",
        },
    )


for router in (
    dashboard_router,
    incidents_router,
    agent_router,
    agent_logs_router,
    integrations_router,
    settings_router,
    analytics_router,
    monitoring_router,
    security_router,
):
    app.include_router(router, prefix="/api/v1")


def main() -> None:
    """Run the API server (``python api_server.py``)."""
    uvicorn.run(
        "api_server:app",
        host=config.api_host,
        port=int(os.environ.get("PORT", config.api_port)),
        reload=config.api_reload,
        workers=1 if config.api_reload else config.api_workers,
        log_level=config.api_log_level.lower(),
    )


if __name__ == "__main__":
    main()
