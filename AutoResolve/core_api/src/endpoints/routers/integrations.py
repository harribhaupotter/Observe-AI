"""Integrations: which external systems AutoResolve uses, and whether they respond.

Every status here comes from a live check (or, for write-only services such as
Slack and Langfuse, from whether credentials are configured). Nothing is
hardcoded.
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Path

from src.endpoints.schemas import (
    Integration,
    IntegrationConfig,
    IntegrationHealth,
    IntegrationStatus,
    IntegrationTestResult,
)
from src.helpers import get_logger
from src.settings import load_runtime_settings

logger = get_logger(__name__)

router = APIRouter(prefix="/integrations", tags=["integrations"])

CheckResult = tuple[IntegrationStatus, str | None]

_HTTP_TIMEOUT = 3.0


async def _http_ok(url: str, **kwargs: Any) -> CheckResult:
    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            response = await client.get(url, **kwargs)
    except httpx.HTTPError as e:
        return IntegrationStatus.ERROR, f"{type(e).__name__}: {e}"
    if response.status_code == 200:
        return IntegrationStatus.CONNECTED, None
    return IntegrationStatus.ERROR, f"HTTP {response.status_code}"


async def _check_kubernetes() -> CheckResult:
    from src.endpoints.routers.incidents import _get_k8s_clients

    def _probe() -> CheckResult:
        core_v1, _ = _get_k8s_clients()
        if core_v1 is None:
            return IntegrationStatus.DISCONNECTED, "No usable kubeconfig"
        try:
            core_v1.list_namespace(limit=1, _request_timeout=_HTTP_TIMEOUT)
        except Exception as e:
            return IntegrationStatus.ERROR, str(e).splitlines()[0]
        return IntegrationStatus.CONNECTED, None

    return await asyncio.get_running_loop().run_in_executor(None, _probe)


async def _check_prometheus() -> CheckResult:
    return await _http_ok(f"{load_runtime_settings().prometheus_url.rstrip('/')}/-/ready")


async def _check_grafana() -> CheckResult:
    s = load_runtime_settings()
    if not s.grafana_url:
        return IntegrationStatus.DISCONNECTED, "GRAFANA_URL not set"
    return await _http_ok(f"{s.grafana_url.rstrip('/')}/api/health")


async def _check_gemini() -> CheckResult:
    s = load_runtime_settings()
    if not s.gemini_api_key:
        return IntegrationStatus.DISCONNECTED, "GEMINI_API_KEY not set"
    # Listing models authenticates the key without spending generation quota.
    return await _http_ok(
        "https://generativelanguage.googleapis.com/v1beta/models",
        params={"pageSize": 1},
        headers={"x-goog-api-key": s.gemini_api_key},
    )


async def _check_slack() -> CheckResult:
    s = load_runtime_settings()
    if not (s.slack_webhook_url or s.slack_bot_token):
        return IntegrationStatus.DISCONNECTED, "SLACK_WEBHOOK_URL / SLACK_BOT_TOKEN not set"
    if not s.slack_enabled:
        return IntegrationStatus.DISCONNECTED, "SLACK_ENABLED=false"
    return IntegrationStatus.CONNECTED, None


async def _check_langfuse() -> CheckResult:
    if os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"):
        return IntegrationStatus.CONNECTED, None
    return IntegrationStatus.DISCONNECTED, "LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY not set"


def _integration_specs() -> dict[str, tuple[list[str], dict[str, Any], Callable[[], Awaitable[CheckResult]]]]:
    s = load_runtime_settings()
    return {
        "gemini": (["incident_analysis"], {"model": s.gemini_model}, _check_gemini),
        "kubernetes": (
            ["pod_status", "logs", "events", "restart_pod", "scale_deployment"],
            {"context": s.k8s_context, "namespace": s.k8s_namespace,
             "destructive_operations": s.k8s_enable_destructive_operations},
            _check_kubernetes,
        ),
        "prometheus": (["metrics", "alerts"], {"url": s.prometheus_url}, _check_prometheus),
        "grafana": (["dashboards"], {"url": s.grafana_url}, _check_grafana),
        "slack": (["notifications", "escalation"], {"channel": s.slack_channel}, _check_slack),
        "langfuse": (["tracing"], {"url": os.getenv("LANGFUSE_BASE_URL", "")}, _check_langfuse),
    }


async def _describe(name: str) -> Integration:
    capabilities, config, check = _integration_specs()[name]
    status, error = await check()
    return Integration(
        name=name,
        type=name,
        status=status,
        capabilities=capabilities,
        config=IntegrationConfig(enabled=True, config=config),
        health=IntegrationHealth(name=name, status=status, last_check=datetime.now(UTC), error=error),
    )


@router.get("/", response_model=list[Integration])
async def list_integrations() -> list[Integration]:
    """Every integration with a live status."""
    return list(await asyncio.gather(*(_describe(name) for name in _integration_specs())))


@router.get("/{integration_name}", response_model=Integration)
async def get_integration(integration_name: str = Path(...)) -> Integration:
    if integration_name not in _integration_specs():
        raise HTTPException(status_code=404, detail="Integration not found")
    return await _describe(integration_name)


@router.post("/{integration_name}/test", response_model=IntegrationTestResult)
async def test_integration(integration_name: str = Path(...)) -> IntegrationTestResult:
    """Run the integration's check and time it."""
    specs = _integration_specs()
    if integration_name not in specs:
        raise HTTPException(status_code=404, detail="Integration not found")
    started = time.perf_counter()
    status, error = await specs[integration_name][2]()
    latency_ms = (time.perf_counter() - started) * 1000
    ok = status == IntegrationStatus.CONNECTED
    return IntegrationTestResult(
        success=ok,
        message=f"{integration_name} is {status.value}" + (f": {error}" if error else ""),
        details={"status": status.value, "error": error},
        latency_ms=round(latency_ms, 1),
    )
