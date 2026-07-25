"""Contract tests for the MCP server's tool surface (no cluster or API needed)."""

from __future__ import annotations

import asyncio
import json

import pytest

mcp_server = pytest.importorskip("mcp_server")

READ_ONLY_TOOLS = {
    "list_incidents", "get_active_incidents", "get_incident", "get_incident_analysis",
    "query_prometheus", "list_pods", "get_pod_status", "get_pod_logs", "get_pod_events",
    "get_namespace_events", "get_deployment_status", "get_cluster_health",
}
CLUSTER_CHANGING_TOOLS = {"restart_pod", "scale_deployment"}


def _tools() -> dict:
    return {t.name: t for t in asyncio.run(mcp_server.mcp.list_tools())}


def test_tool_names_are_unique_and_complete() -> None:
    names = [t.name for t in asyncio.run(mcp_server.mcp.list_tools())]
    assert len(names) == len(set(names))
    assert set(names) == READ_ONLY_TOOLS | CLUSTER_CHANGING_TOOLS | {"create_incident"}


def test_annotations_mark_read_only_and_destructive_tools() -> None:
    tools = _tools()
    for name in READ_ONLY_TOOLS:
        assert tools[name].annotations.readOnlyHint is True, name
    for name in CLUSTER_CHANGING_TOOLS:
        assert tools[name].annotations.destructiveHint is True, name


@pytest.mark.parametrize(
    ("tool", "args"),
    [("restart_pod", {"pod_name": "p"}), ("scale_deployment", {"deployment_name": "d", "replicas": 2})],
)
def test_cluster_changes_are_refused_by_default(monkeypatch: pytest.MonkeyPatch, tool: str, args: dict) -> None:
    monkeypatch.setattr(mcp_server, "ALLOW_CLUSTER_CHANGES", False)
    result = asyncio.run(mcp_server.mcp.call_tool(tool, args))
    content = result[0] if isinstance(result, tuple) else result
    payload = json.loads(content[0].text)
    assert "disabled" in payload["error"]
