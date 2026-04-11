"""
API routes for real-time agent logs streaming.
"""
import uuid

from fastapi import APIRouter, Query, Request

from ..log_streaming import create_sse_response, log_stream_manager

router = APIRouter(
    prefix="/agent-logs",
    tags=["agent-logs"],
    responses={404: {"description": "Not found"}},
)


@router.get("/stream")
async def stream_agent_logs(
    request: Request,
    anomaly_identifier: str | None = Query(None, description="Filter logs to a specific incident ID"),
    client_id: str | None = Query(None, description="Client ID for the connection"),
):
    """Stream real-time AI agent logs via Server-Sent Events (SSE).

    Pass ?anomaly_identifier=<id> to receive only logs for that incident.
    Without the filter, all logs are streamed.
    """
    if not client_id:
        client_id = str(uuid.uuid4())

    return create_sse_response(request, client_id, anomaly_identifier)


@router.post("/test")
async def test_log_stream():
    """
    Test endpoint to generate sample log entries.
    
    This endpoint is useful for testing the log streaming functionality
    without triggering actual PagerDuty webhooks.
    """
    anomaly_identifier = f"test-{uuid.uuid4().hex[:8]}"

    # Simulate AI agent activation
    await log_stream_manager.log_alert(
        "🚨 AI AGENT ACTIVATED - Processing test incident",
        anomaly_identifier=anomaly_identifier,
        stage="activation",
        progress=0.0
    )

    # Simulate webhook received
    await log_stream_manager.log_info(
        "📨 PAGERDUTY WEBHOOK RECEIVED!",
        anomaly_identifier=anomaly_identifier,
        stage="webhook_received",
        progress=0.1,
        metadata={
            "webhook_type": "incident.triggered",
            "service": "test-service"
        }
    )

    # Simulate agent triggered
    await log_stream_manager.log_info(
        "🤖 ONCALL AGENT TRIGGERED",
        anomaly_identifier=anomaly_identifier,
        stage="agent_triggered",
        progress=0.2
    )

    # Simulate context gathering
    await log_stream_manager.log_info(
        "🔍 Gathering context from Kubernetes integration",
        anomaly_identifier=anomaly_identifier,
        integration="kubernetes",
        stage="gathering_context",
        progress=0.3
    )

    await log_stream_manager.log_info(
        "🔍 Gathering context from GitHub integration",
        anomaly_identifier=anomaly_identifier,
        integration="github",
        stage="gathering_context",
        progress=0.4
    )

    # Simulate Claude analysis
    await log_stream_manager.log_info(
        "🤖 Starting Claude analysis...",
        anomaly_identifier=anomaly_identifier,
        stage="claude_analysis",
        progress=0.5
    )

    await log_stream_manager.log_info(
        "📊 Claude is analyzing the incident context",
        anomaly_identifier=anomaly_identifier,
        stage="claude_analysis",
        progress=0.7
    )

    # Simulate completion
    await log_stream_manager.log_success(
        "✅ AI ANALYSIS COMPLETE - 3.45s response time",
        anomaly_identifier=anomaly_identifier,
        stage="complete",
        progress=1.0,
        metadata={
            "response_time": "3.45s",
            "actions_recommended": 3,
            "severity": "high"
        }
    )

    return {
        "success": True,
        "message": "Test logs generated successfully",
        "anomaly_identifier": anomaly_identifier
    }
