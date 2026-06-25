"""Workspace settings.

Demo data: kept in memory and reset on restart (header X-Data-Source: demo).
"""

import json
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import JSONResponse

from src.endpoints.schemas import (
    ActionType,
    AISettings,
    AlertSettings,
    AutomationSettings,
    GlobalSettings,
    IntegrationConfig,
    IntegrationTestResult,
    NotificationSettings,
    SecuritySettings,
    Severity,
    SuccessResponse,
)
from src.endpoints.demo import DEMO_TAG
from src.helpers import get_logger
from src.settings import load_runtime_settings

logger = get_logger(__name__)
router = APIRouter(prefix="/settings", tags=["settings", DEMO_TAG])

# Demo settings: held in memory and reset on restart. The incident pipeline
# reads its real configuration from environment variables and the agent
# settings table (see /api/v1/agent/config), not from here.
GLOBAL_SETTINGS = GlobalSettings(
    organization_name="AutoResolve Demo",
    timezone="UTC",
    retention_days=90,
    ai=AISettings(
        model=load_runtime_settings().gemini_model,
        additional_context="Act as the first responder for Kubernetes incidents.",
        auto_analyze=True,
        confidence_threshold=0.8,
        max_tokens=4000,
        temperature=0.3
    ),
    alerts=AlertSettings(
        priority_threshold=Severity.HIGH,
        auto_acknowledge=False,
        deduplication_enabled=True,
        deduplication_window_minutes=15,
        escalation_delay_minutes=30
    ),
    security=SecuritySettings(
        audit_logs_enabled=True,
        data_retention_days=90,
        require_2fa=False,
        session_timeout_minutes=480,
        ip_whitelist=[]
    ),
    notifications=NotificationSettings(
        email_enabled=False,
        slack_enabled=True,
        slack_channel=load_runtime_settings().slack_channel,
        severity_threshold=Severity.MEDIUM,
        quiet_hours_enabled=False,
        quiet_hours_start="22:00",
        quiet_hours_end="08:00"
    ),
    automation=AutomationSettings(
        auto_acknowledge=True,
        auto_resolve=False,
        require_approval_for_actions=True,
        max_automated_actions=5,
        allowed_action_types=[
            ActionType.RESTART_POD,
            ActionType.SCALE_DEPLOYMENT,
            ActionType.RUN_DIAGNOSTICS,
        ]
    ),
    integrations={
        "kubernetes": IntegrationConfig(enabled=True, config={"namespace": "default"}),
        "slack": IntegrationConfig(enabled=True, config={"channel": "#incidents"}),
        "grafana": IntegrationConfig(enabled=True, config={}),
    }
)


@router.get("/", response_model=GlobalSettings)
async def get_settings() -> GlobalSettings:
    """Get all system settings."""
    try:
        return GLOBAL_SETTINGS
    except Exception as e:
        logger.error(f"Error fetching settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/", response_model=SuccessResponse)
async def update_settings(
    settings: GlobalSettings = Body(..., description="Updated settings")
) -> SuccessResponse:
    """Update system settings."""
    try:
        global GLOBAL_SETTINGS
        GLOBAL_SETTINGS = settings

        logger.info("Global settings updated")

        # Log audit trail
        from src.endpoints.routers.security import AuditAction, create_audit_log
        create_audit_log(
            action=AuditAction.SETTINGS_CHANGED,
            user="admin@example.com",  # In real app, get from auth
            resource_type="settings",
            resource_id="global",
            details={"settings": settings.dict()}
        )

        return SuccessResponse(
            success=True,
            message="Settings updated successfully"
        )
    except Exception as e:
        logger.error(f"Error updating settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/notifications", response_model=NotificationSettings)
async def get_notification_settings() -> NotificationSettings:
    """Get notification settings."""
    try:
        return GLOBAL_SETTINGS.notifications
    except Exception as e:
        logger.error(f"Error fetching notification settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/notifications", response_model=SuccessResponse)
async def update_notification_settings(
    settings: NotificationSettings = Body(..., description="Notification settings")
) -> SuccessResponse:
    """Update notification settings."""
    try:
        GLOBAL_SETTINGS.notifications = settings

        logger.info("Notification settings updated")

        return SuccessResponse(
            success=True,
            message="Notification settings updated successfully"
        )
    except Exception as e:
        logger.error(f"Error updating notification settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/automation", response_model=AutomationSettings)
async def get_automation_settings() -> AutomationSettings:
    """Get automation settings."""
    try:
        return GLOBAL_SETTINGS.automation
    except Exception as e:
        logger.error(f"Error fetching automation settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/automation", response_model=SuccessResponse)
async def update_automation_settings(
    settings: AutomationSettings = Body(..., description="Automation settings")
) -> SuccessResponse:
    """Update automation settings."""
    try:
        GLOBAL_SETTINGS.automation = settings

        logger.info("Automation settings updated")

        return SuccessResponse(
            success=True,
            message="Automation settings updated successfully"
        )
    except Exception as e:
        logger.error(f"Error updating automation settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/escalation-policies")
async def get_escalation_policies() -> JSONResponse:
    """Get escalation policies."""
    try:
        policies = [
            {
                "id": "policy-001",
                "name": "Critical Incident Escalation",
                "description": "Escalation for critical production incidents",
                "levels": [
                    {
                        "level": 1,
                        "delay_minutes": 0,
                        "targets": ["oncall-primary@example.com"],
                        "notification_methods": ["email", "slack", "phone"]
                    },
                    {
                        "level": 2,
                        "delay_minutes": 15,
                        "targets": ["oncall-secondary@example.com", "team-lead@example.com"],
                        "notification_methods": ["email", "slack", "phone"]
                    },
                    {
                        "level": 3,
                        "delay_minutes": 30,
                        "targets": ["engineering-manager@example.com"],
                        "notification_methods": ["phone"]
                    }
                ],
                "active": True
            },
            {
                "id": "policy-002",
                "name": "Standard Incident Escalation",
                "description": "Default escalation for non-critical incidents",
                "levels": [
                    {
                        "level": 1,
                        "delay_minutes": 0,
                        "targets": ["oncall-primary@example.com"],
                        "notification_methods": ["email", "slack"]
                    },
                    {
                        "level": 2,
                        "delay_minutes": 30,
                        "targets": ["oncall-secondary@example.com"],
                        "notification_methods": ["email", "slack"]
                    }
                ],
                "active": True
            }
        ]

        return JSONResponse(content={
            "policies": policies,
            "total": len(policies)
        })
    except Exception as e:
        logger.error(f"Error fetching escalation policies: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/oncall-schedules")
async def get_oncall_schedules() -> JSONResponse:
    """Get on-call schedules."""
    try:
        schedules = [
            {
                "id": "schedule-001",
                "name": "Primary On-Call",
                "timezone": "UTC",
                "rotation_type": "weekly",
                "current_oncall": "alice@example.com",
                "next_rotation": (datetime.now(UTC).replace(hour=0, minute=0, second=0) + timedelta(days=7)).isoformat(),
                "members": [
                    {"email": "alice@example.com", "name": "Alice Smith"},
                    {"email": "bob@example.com", "name": "Bob Johnson"},
                    {"email": "charlie@example.com", "name": "Charlie Brown"},
                    {"email": "diana@example.com", "name": "Diana Prince"}
                ]
            },
            {
                "id": "schedule-002",
                "name": "Secondary On-Call",
                "timezone": "UTC",
                "rotation_type": "weekly",
                "current_oncall": "eve@example.com",
                "next_rotation": (datetime.now(UTC).replace(hour=0, minute=0, second=0) + timedelta(days=7)).isoformat(),
                "members": [
                    {"email": "eve@example.com", "name": "Eve Wilson"},
                    {"email": "frank@example.com", "name": "Frank Miller"},
                    {"email": "grace@example.com", "name": "Grace Lee"},
                    {"email": "henry@example.com", "name": "Henry Davis"}
                ]
            }
        ]

        return JSONResponse(content={
            "schedules": schedules,
            "total": len(schedules)
        })
    except Exception as e:
        logger.error(f"Error fetching on-call schedules: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/templates")
async def get_templates() -> JSONResponse:
    """Get incident response templates."""
    try:
        templates = [
            {
                "id": "template-001",
                "name": "Database Outage",
                "category": "infrastructure",
                "description": "Template for database-related incidents",
                "steps": [
                    "Check database connection and status",
                    "Review recent changes and deployments",
                    "Check disk space and resource usage",
                    "Review slow query logs",
                    "Implement immediate mitigation",
                    "Document root cause"
                ],
                "required_integrations": ["prometheus", "slack"],
                "estimated_duration_minutes": 45
            },
            {
                "id": "template-002",
                "name": "API Performance Degradation",
                "category": "application",
                "description": "Template for API performance issues",
                "steps": [
                    "Check API response times and error rates",
                    "Review traffic patterns",
                    "Check upstream dependencies",
                    "Scale if necessary",
                    "Enable caching if applicable",
                    "Monitor recovery"
                ],
                "required_integrations": ["kubernetes", "datadog"],
                "estimated_duration_minutes": 30
            },
            {
                "id": "template-003",
                "name": "Security Incident",
                "category": "security",
                "description": "Template for security-related incidents",
                "steps": [
                    "Isolate affected systems",
                    "Preserve evidence and logs",
                    "Assess scope of breach",
                    "Implement containment measures",
                    "Notify security team",
                    "Begin forensic analysis"
                ],
                "required_integrations": ["github", "slack"],
                "estimated_duration_minutes": 120
            }
        ]

        return JSONResponse(content={
            "templates": templates,
            "total": len(templates)
        })
    except Exception as e:
        logger.error(f"Error fetching templates: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/knowledge-base")
async def get_knowledge_base_settings() -> JSONResponse:
    """Get knowledge base configuration."""
    try:
        kb_settings = {
            "enabled": True,
            "sources": [
                {
                    "type": "internal_wiki",
                    "url": "https://wiki.example.com",
                    "enabled": True,
                    "last_sync": (datetime.now(UTC) - timedelta(hours=2)).isoformat()
                },
                {
                    "type": "runbooks",
                    "url": "https://runbooks.example.com",
                    "enabled": True,
                    "last_sync": (datetime.now(UTC) - timedelta(hours=1)).isoformat()
                },
                {
                    "type": "github_issues",
                    "url": "https://github.com/acme-corp/issues",
                    "enabled": True,
                    "last_sync": (datetime.now(UTC) - timedelta(minutes=30)).isoformat()
                }
            ],
            "indexing": {
                "total_documents": 1523,
                "last_full_index": (datetime.now(UTC) - timedelta(days=1)).isoformat(),
                "index_frequency": "daily",
                "vector_store": "enabled"
            },
            "ai_features": {
                "auto_suggestions": True,
                "similarity_threshold": 0.75,
                "max_suggestions": 5
            }
        }

        return JSONResponse(content=kb_settings)
    except Exception as e:
        logger.error(f"Error fetching knowledge base settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


_BACKUPS: dict[str, dict] = {}


@router.post("/backup")
async def create_settings_backup() -> SuccessResponse:
    """Snapshot the current settings (kept in memory, like the settings themselves)."""
    global GLOBAL_SETTINGS
    backup_id = f"backup-{int(datetime.now(UTC).timestamp() * 1000)}"
    snapshot = GLOBAL_SETTINGS.model_dump(mode="json")
    _BACKUPS[backup_id] = {"created_at": datetime.now(UTC).isoformat(), "settings": snapshot}
    logger.info(f"Created settings backup: {backup_id}")
    return SuccessResponse(
        message="Settings backup created",
        data={"backup_id": backup_id, "size_bytes": len(json.dumps(snapshot))},
    )


@router.post("/restore/{backup_id}")
async def restore_settings_backup(backup_id: str) -> SuccessResponse:
    """Restore settings from an earlier backup."""
    global GLOBAL_SETTINGS
    backup = _BACKUPS.get(backup_id)
    if backup is None:
        raise HTTPException(status_code=404, detail="Backup not found")
    GLOBAL_SETTINGS = GlobalSettings.model_validate(backup["settings"])
    logger.info(f"Restored settings from backup: {backup_id}")
    return SuccessResponse(message=f"Settings restored from backup {backup_id}")


# Individual settings sections
@router.get("/ai", response_model=AISettings)
async def get_ai_settings() -> AISettings:
    """Get AI configuration settings."""
    try:
        return GLOBAL_SETTINGS.ai
    except Exception as e:
        logger.error(f"Error fetching AI settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/ai", response_model=SuccessResponse)
async def update_ai_settings(
    settings: AISettings = Body(..., description="AI settings")
) -> SuccessResponse:
    """Update AI configuration settings."""
    try:
        GLOBAL_SETTINGS.ai = settings
        logger.info("AI settings updated")

        return SuccessResponse(
            success=True,
            message="AI settings updated successfully"
        )
    except Exception as e:
        logger.error(f"Error updating AI settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/alerts", response_model=AlertSettings)
async def get_alert_settings() -> AlertSettings:
    """Get alert processing settings."""
    try:
        return GLOBAL_SETTINGS.alerts
    except Exception as e:
        logger.error(f"Error fetching alert settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/alerts", response_model=SuccessResponse)
async def update_alert_settings(
    settings: AlertSettings = Body(..., description="Alert settings")
) -> SuccessResponse:
    """Update alert processing settings."""
    try:
        GLOBAL_SETTINGS.alerts = settings
        logger.info("Alert settings updated")

        return SuccessResponse(
            success=True,
            message="Alert settings updated successfully"
        )
    except Exception as e:
        logger.error(f"Error updating alert settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/security", response_model=SecuritySettings)
async def get_security_settings() -> SecuritySettings:
    """Get security and compliance settings."""
    try:
        return GLOBAL_SETTINGS.security
    except Exception as e:
        logger.error(f"Error fetching security settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/security", response_model=SuccessResponse)
async def update_security_settings(
    settings: SecuritySettings = Body(..., description="Security settings")
) -> SuccessResponse:
    """Update security and compliance settings."""
    try:
        GLOBAL_SETTINGS.security = settings
        logger.info("Security settings updated")

        return SuccessResponse(
            success=True,
            message="Security settings updated successfully"
        )
    except Exception as e:
        logger.error(f"Error updating security settings: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/integrations/{integration_name}/test", response_model=IntegrationTestResult)
async def test_integration_connection(integration_name: str) -> IntegrationTestResult:
    """Test an integration (same check as POST /integrations/{name}/test)."""
    from src.endpoints.routers.integrations import test_integration

    return await test_integration(integration_name)
