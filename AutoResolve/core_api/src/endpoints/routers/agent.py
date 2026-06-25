"""AI agent controls: status, on/off toggle, mode (YOLO), emergency stop.

The agent itself is the incident pipeline in ``incidents.py``. These endpoints
read and change the settings it checks before analysing an incident and
before applying a fix. Settings are persisted in Postgres (``agent_settings``).

Modes:
    plan      analyse and recommend; humans run fixes (default)
    approval  same as plan for automatic fixes
    elite     "YOLO mode": the agent applies fixes itself. Also requires
              K8S_ENABLE_DESTRUCTIVE_OPERATIONS=true on the deployment.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException

from src.core_services import agent_settings_service
from src.endpoints.schemas import (
    AgentStatus,
    AIAgentConfig,
    AIAgentConfigUpdate,
    AIMode,
    NotificationPreferences,
    RiskLevel,
    SuccessResponse,
)
from src.helpers import get_logger
from src.settings import load_runtime_settings

logger = get_logger(__name__)

router = APIRouter(prefix="/agent", tags=["ai-agent"])

_STARTED_AT = datetime.now(UTC)


def _to_config(settings: dict[str, Any]) -> AIAgentConfig:
    return AIAgentConfig(
        mode=AIMode(settings["mode"]),
        confidence_threshold=settings["confidence_threshold"],
        risk_matrix=settings["risk_matrix"],
        auto_execute_enabled=settings["auto_execute_enabled"],
        approval_required_for=[RiskLevel(r) for r in settings["approval_required_for"]],
        notification_preferences=NotificationPreferences(**settings["notification_preferences"]),
    )


def _configured_integrations() -> list[str]:
    runtime = load_runtime_settings()
    import os

    names = []
    if runtime.gemini_api_key:
        names.append("gemini")
    if runtime.k8s_enabled:
        names.append("kubernetes")
    if runtime.prometheus_url:
        names.append("prometheus")
    if runtime.grafana_url:
        names.append("grafana")
    if runtime.slack_enabled and (runtime.slack_webhook_url or runtime.slack_bot_token):
        names.append("slack")
    if os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"):
        names.append("langfuse")
    return names


@router.get("/status", response_model=AgentStatus)
async def get_agent_status() -> AgentStatus:
    """Process uptime and which integrations are configured."""
    return AgentStatus(
        status="healthy",
        version="1.0.0",
        uptime_seconds=(datetime.now(UTC) - _STARTED_AT).total_seconds(),
        incidents_processed_today=0,
        average_response_time_ms=0.0,
        queue_size=0,
        active_integrations=_configured_integrations(),
    )


@router.get("/config", response_model=AIAgentConfig)
async def get_agent_config() -> AIAgentConfig:
    """Current agent configuration, including the mode (``elite`` = YOLO)."""
    try:
        return _to_config(await agent_settings_service.get_agent_settings(user_id=1))
    except Exception as e:
        logger.error(f"Error loading agent config: {e}")
        raise HTTPException(status_code=503, detail="Agent settings unavailable") from e


@router.put("/config", response_model=AIAgentConfig)
async def update_agent_config(config_update: AIAgentConfigUpdate) -> AIAgentConfig:
    """Update the agent configuration. Set ``mode`` to ``elite`` to enable YOLO mode."""
    updates: dict[str, Any] = {}
    for key, value in config_update.model_dump(exclude_unset=True).items():
        if key == "mode":
            updates["mode"] = AIMode(value).value
        elif key == "approval_required_for":
            updates[key] = [RiskLevel(r).value for r in value]
        else:
            updates[key] = value
    try:
        saved = await agent_settings_service.update_agent_settings(user_id=1, updates=updates)
    except Exception as e:
        logger.error(f"Error saving agent config: {e}")
        raise HTTPException(status_code=503, detail="Agent settings unavailable") from e
    if "mode" in updates:
        logger.warning(f"Agent mode set to {updates['mode']}")
    return _to_config(saved)


@router.get("/toggle")
async def get_ai_agent_toggle() -> dict[str, Any]:
    """Whether incoming incidents are analysed (env var AND dashboard toggle)."""
    env_enabled = load_runtime_settings().ai_agent_enabled
    try:
        ui_enabled = await agent_settings_service.is_ai_agent_enabled(user_id=1)
    except Exception as e:
        raise HTTPException(status_code=503, detail="Agent settings unavailable") from e
    if not env_enabled:
        message, disabled_by = "AI agent is DISABLED via environment variable (AI_AGENT_ENABLED=false)", "environment_variable"
    elif not ui_enabled:
        message, disabled_by = "AI agent is DISABLED via dashboard toggle", "ui_toggle"
    else:
        message, disabled_by = "AI agent is ENABLED", None
    return {
        "ai_agent_enabled": env_enabled and ui_enabled,
        "env_var_enabled": env_enabled,
        "ui_toggle_enabled": ui_enabled,
        "disabled_by": disabled_by,
        "message": message,
    }


@router.post("/toggle")
async def set_ai_agent_toggle(enabled: bool) -> dict[str, Any]:
    """Turn AI analysis of incoming incidents on or off."""
    env_enabled = load_runtime_settings().ai_agent_enabled
    try:
        saved = await agent_settings_service.set_ai_agent_enabled(user_id=1, enabled=enabled)
    except Exception as e:
        raise HTTPException(status_code=503, detail="Agent settings unavailable") from e
    ui_enabled = saved.get("ai_agent_enabled", enabled)
    logger.info(f"AI agent toggle set to {enabled}")
    return {
        "success": True,
        "ai_agent_enabled": env_enabled and ui_enabled,
        "env_var_enabled": env_enabled,
        "ui_toggle_enabled": ui_enabled,
        "message": "AI agent enabled" if enabled else "AI agent disabled",
    }


@router.post("/emergency-stop", response_model=SuccessResponse)
async def emergency_stop() -> SuccessResponse:
    """Stop all automation: disable analysis and leave YOLO mode."""
    try:
        await agent_settings_service.update_agent_settings(user_id=1, updates={"mode": AIMode.PLAN.value})
        await agent_settings_service.set_ai_agent_enabled(user_id=1, enabled=False)
    except Exception as e:
        raise HTTPException(status_code=503, detail="Agent settings unavailable") from e
    logger.warning("Emergency stop: AI agent disabled and YOLO mode turned off")
    return SuccessResponse(
        message="Emergency stop: AI agent disabled and YOLO mode turned off",
        data={"timestamp": datetime.now(UTC).isoformat()},
    )
