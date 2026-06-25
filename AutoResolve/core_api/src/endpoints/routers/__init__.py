"""API routers package."""

from .agent import router as agent_router
from .agent_logs import router as agent_logs_router
from .analytics import router as analytics_router
from .dashboard import router as dashboard_router
from .incidents import router as incidents_router
from .integrations import router as integrations_router
from .monitoring import router as monitoring_router
from .security import router as security_router
from .settings import router as settings_router

__all__ = [
    "agent_logs_router",
    "agent_router",
    "analytics_router",
    "dashboard_router",
    "incidents_router",
    "integrations_router",
    "monitoring_router",
    "security_router",
    "settings_router",
]
