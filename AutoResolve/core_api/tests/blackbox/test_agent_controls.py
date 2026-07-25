"""Agent controls (AI toggle, YOLO mode, emergency stop) and integration checks."""

from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest

AGENT = "/api/v1/agent"


@pytest.fixture
def restore_agent_state(api: httpx.Client) -> Iterator[None]:
    """Put the agent mode and toggle back the way the test found them."""
    mode = api.get(f"{AGENT}/config").json()["mode"]
    enabled = api.get(f"{AGENT}/toggle").json()["ui_toggle_enabled"]
    yield
    api.put(f"{AGENT}/config", json={"mode": mode})
    api.post(f"{AGENT}/toggle", params={"enabled": enabled})


def test_yolo_mode_round_trip(api: httpx.Client, restore_agent_state: None) -> None:
    on = api.put(f"{AGENT}/config", json={"mode": "elite"})
    assert on.status_code == 200
    assert on.json()["mode"] == "elite"
    assert api.get(f"{AGENT}/config").json()["mode"] == "elite"

    off = api.put(f"{AGENT}/config", json={"mode": "plan"})
    assert off.json()["mode"] == "plan"


def test_invalid_mode_is_rejected(api: httpx.Client) -> None:
    assert api.put(f"{AGENT}/config", json={"mode": "chaos"}).status_code == 422


def test_ai_toggle_round_trip(api: httpx.Client, restore_agent_state: None) -> None:
    off = api.post(f"{AGENT}/toggle", params={"enabled": False}).json()
    assert off["ui_toggle_enabled"] is False
    assert off["ai_agent_enabled"] is False
    state = api.get(f"{AGENT}/toggle").json()
    assert state["disabled_by"] in {"ui_toggle", "environment_variable"}

    on = api.post(f"{AGENT}/toggle", params={"enabled": True}).json()
    assert on["ui_toggle_enabled"] is True


def test_emergency_stop_disables_agent_and_yolo(api: httpx.Client, restore_agent_state: None) -> None:
    api.put(f"{AGENT}/config", json={"mode": "elite"})
    api.post(f"{AGENT}/toggle", params={"enabled": True})

    response = api.post(f"{AGENT}/emergency-stop")
    assert response.status_code == 200
    assert api.get(f"{AGENT}/config").json()["mode"] == "plan"
    assert api.get(f"{AGENT}/toggle").json()["ui_toggle_enabled"] is False


def test_integrations_report_live_status(api: httpx.Client) -> None:
    integrations = {i["name"]: i for i in api.get("/api/v1/integrations/").json()}

    assert {"gemini", "kubernetes", "prometheus", "grafana", "slack", "langfuse"} <= set(integrations)
    for item in integrations.values():
        assert item["status"] in {"connected", "disconnected", "error"}
        assert item["health"]["last_check"]


def test_integration_test_endpoint(api: httpx.Client) -> None:
    result = api.post("/api/v1/integrations/kubernetes/test").json()
    assert isinstance(result["success"], bool)
    assert result["latency_ms"] >= 0
    assert api.post("/api/v1/integrations/notion/test").status_code == 404


@pytest.mark.parametrize("path", ["/api/v1/analytics/patterns", "/api/v1/monitoring/metrics", "/api/v1/settings/"])
def test_demo_endpoints_are_labelled(api: httpx.Client, path: str) -> None:
    response = api.get(path)
    assert response.status_code == 200
    assert response.headers.get("x-data-source") == "demo"


def test_real_endpoints_are_not_labelled_demo(api: httpx.Client) -> None:
    assert "x-data-source" not in api.get("/api/v1/dashboard/stats").headers


@pytest.mark.parametrize(
    "path",
    ["/api/v1/alerts/", "/api/v1/alert-tracking/plans", "/api/v1/api-keys", "/api/v1/notion-activity/", "/api/v1/webhook/pagerduty",
     "/api/v1/dashboard/metrics", "/api/v1/dashboard/incidents", "/api/v1/dashboard/ai-actions"],
)
def test_removed_endpoints_are_gone(api: httpx.Client, path: str) -> None:
    assert api.get(path).status_code in {404, 405}
