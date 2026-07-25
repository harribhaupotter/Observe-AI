"""Health, dashboard, agent and settings endpoints, as seen by an HTTP client."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx


def test_root_reports_service(api: httpx.Client) -> None:
    body = api.get("/").json()
    assert body["status"] == "healthy"
    assert "version" in body


def test_health_checks_database(api: httpx.Client) -> None:
    body = api.get("/health").json()
    assert body["status"] == "healthy"
    assert body["checks"]["database"] == "healthy"


def test_openapi_schema_is_served(api: httpx.Client) -> None:
    paths = api.get("/openapi.json").json()["paths"]
    assert "/api/v1/incidents/" in paths


def test_dashboard_stats_count_incidents(api: httpx.Client, make_incident: Callable[..., dict[str, Any]]) -> None:
    make_incident()
    stats = api.get("/api/v1/dashboard/stats").json()

    assert stats["incidents_total"] >= 1
    assert stats["by_severity"].get("low", 0) >= 1
    for key in ("incidents_active", "incidents_resolved_today", "health_score"):
        assert key in stats


def test_activity_feed_includes_new_incident(api: httpx.Client, make_incident: Callable[..., dict[str, Any]]) -> None:
    created = make_incident()
    feed = api.get("/api/v1/dashboard/activity-feed", params={"limit": 50}).json()

    assert {"id", "incident_id", "incident_title", "timestamp", "type", "message", "user"} <= set(feed["activities"][0])
    assert created["id"] in {a["incident_id"] for a in feed["activities"]}


def test_severity_breakdown_counts_open_incidents_only(api: httpx.Client, make_incident: Callable[..., dict[str, Any]]) -> None:
    incident = make_incident()
    before = api.get("/api/v1/dashboard/stats").json()["by_severity"].get("low", 0)
    api.post(f"/api/v1/incidents/{incident['id']}/resolve", params={"resolution": "test", "user": "blackbox"})
    after = api.get("/api/v1/dashboard/stats").json()["by_severity"].get("low", 0)

    assert after == before - 1


def test_agent_status(api: httpx.Client) -> None:
    body = api.get("/api/v1/agent/status").json()
    assert body["status"] == "healthy"


def test_agent_toggle_state(api: httpx.Client) -> None:
    body = api.get("/api/v1/agent/toggle").json()
    assert isinstance(body["ai_agent_enabled"], bool)


def test_agent_config(api: httpx.Client) -> None:
    body = api.get("/api/v1/agent/config").json()
    assert body["mode"] in {"plan", "approval", "elite"}
    assert "confidence_threshold" in body


def test_integrations_list(api: httpx.Client) -> None:
    body = api.get("/api/v1/integrations/").json()
    assert isinstance(body, list)
    assert "kubernetes" in {i["name"] for i in body}


def test_settings(api: httpx.Client) -> None:
    response = api.get("/api/v1/settings/")
    assert response.status_code == 200
    assert "ai" in response.json()
