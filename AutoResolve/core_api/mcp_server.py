"""AutoResolve MCP server: incidents, Prometheus and Kubernetes tools over stdio.

One server for MCP clients (Claude Desktop, Claude Code, Cursor, ...):

* Incident tools talk to the AutoResolve API (``AUTORESOLVE_API_URL``).
* ``query_prometheus`` talks to Prometheus (``PROMETHEUS_URL``).
* Kubernetes tools use ``KUBECONFIG`` / ``K8S_CONTEXT`` with TLS verification on.
* ``restart_pod`` and ``scale_deployment`` change the cluster. They refuse to run
  unless ``MCP_ALLOW_CLUSTER_CHANGES=true`` is set for this server.

Run::

    uv run python mcp_server.py

Client configuration example::

    {
      "mcpServers": {
        "autoresolve": {
          "command": "uv",
          "args": ["--directory", "/path/to/AutoResolve/core_api", "run", "python", "mcp_server.py"],
          "env": {
            "AUTORESOLVE_API_URL": "http://localhost:8000",
            "PROMETHEUS_URL": "http://localhost:9090",
            "K8S_CONTEXT": "kind-oncall-test"
          }
        }
      }
    }
"""

from __future__ import annotations

import os
from functools import cache
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

API_URL = os.environ.get("AUTORESOLVE_API_URL", "http://localhost:8000").rstrip("/")
PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://localhost:9090").rstrip("/")
K8S_CONTEXT = os.environ.get("K8S_CONTEXT") or None
ALLOW_CLUSTER_CHANGES = os.environ.get("MCP_ALLOW_CLUSTER_CHANGES", "false").lower() == "true"
CRASH_REASONS = ("CrashLoopBackOff", "OOMKilled", "Error", "ImagePullBackOff", "ErrImagePull")

mcp = FastMCP("autoresolve")

READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=True)
WRITES = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)
CHANGES_CLUSTER = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True)


# ── helpers ───────────────────────────────────────────────────────────────────


def _api(method: str, path: str, **kwargs: Any) -> Any:
    try:
        response = httpx.request(method, f"{API_URL}{path}", timeout=15.0, **kwargs)
    except httpx.HTTPError as e:
        return {"error": f"AutoResolve API unreachable at {API_URL}: {e}"}
    if response.status_code >= 400:
        return {"error": f"HTTP {response.status_code}", "detail": response.text[:500]}
    return response.json()


@cache
def _k8s() -> tuple[Any, Any]:
    from kubernetes import client, config

    api_client = config.new_client_from_config(context=K8S_CONTEXT)
    return client.CoreV1Api(api_client), client.AppsV1Api(api_client)


def _k8s_call(fn: Any) -> Any:
    try:
        core_v1, apps_v1 = _k8s()
    except Exception as e:
        _k8s.cache_clear()
        return {"error": f"Kubernetes unavailable: {e}"}
    try:
        return fn(core_v1, apps_v1)
    except Exception as e:
        return {"error": str(e).splitlines()[0]}


def _pod_summary(pod: Any) -> dict[str, Any]:
    statuses = pod.status.container_statuses or []
    reason = ""
    for cs in statuses:
        state = cs.state
        if state and state.waiting and state.waiting.reason:
            reason = state.waiting.reason
        elif state and state.terminated and state.terminated.reason:
            reason = state.terminated.reason
    return {
        "name": pod.metadata.name,
        "namespace": pod.metadata.namespace,
        "phase": pod.status.phase or "Unknown",
        "ready": bool(statuses) and all(cs.ready for cs in statuses),
        "restarts": sum(cs.restart_count for cs in statuses),
        "reason": reason,
        "node": pod.spec.node_name,
    }


def _cluster_changes_blocked() -> dict[str, Any] | None:
    if ALLOW_CLUSTER_CHANGES:
        return None
    return {
        "error": "Cluster changes are disabled for this MCP server.",
        "hint": "Set MCP_ALLOW_CLUSTER_CHANGES=true in the server's environment to allow them.",
    }


# ── incidents (AutoResolve API) ───────────────────────────────────────────────


@mcp.tool(annotations=READ_ONLY)
def list_incidents(severity: str = "", status: str = "", limit: int = 20) -> Any:
    """List recent incidents, newest first. Filter by severity (low|medium|high|critical)
    and/or status (triggered|acknowledged|resolved)."""
    params: dict[str, Any] = {"page_size": max(1, min(limit, 100))}
    if severity:
        params["severity"] = severity
    if status:
        params["status"] = status
    data = _api("GET", "/api/v1/incidents/", params=params)
    if "error" in data:
        return data
    return {
        "total": data.get("total"),
        "incidents": [
            {k: i.get(k) for k in ("id", "title", "severity", "status", "service_name", "created_at")}
            for i in data.get("incidents", [])
        ],
    }


@mcp.tool(annotations=READ_ONLY)
def get_active_incidents() -> Any:
    """Incidents that are not resolved yet."""
    data = _api("GET", "/api/v1/incidents/", params={"page_size": 100})
    if "error" in data:
        return data
    active = [i for i in data.get("incidents", []) if i.get("status") not in ("resolved", "closed")]
    return {
        "active": len(active),
        "incidents": [
            {k: i.get(k) for k in ("id", "title", "severity", "status", "service_name", "created_at")}
            for i in active
        ],
    }


@mcp.tool(annotations=READ_ONLY)
def get_incident(incident_id: str) -> Any:
    """Full incident record: metadata, timeline, actions taken and AI analysis."""
    return _api("GET", f"/api/v1/incidents/{incident_id}")


@mcp.tool(annotations=READ_ONLY)
def get_incident_analysis(incident_id: str) -> Any:
    """The AI analysis for an incident: summary, strategy, tools run and fix verification.
    Returns status "pending" while analysis is still running."""
    return _api("GET", f"/api/v1/incidents/{incident_id}/analysis")


@mcp.tool(annotations=WRITES)
def create_incident(
    title: str,
    service_name: str,
    severity: str = "high",
    description: str = "",
    namespace: str = "",
    pod_name: str = "",
) -> Any:
    """Create an incident. If AI analysis is on, the agent investigates it in the
    background (usually under 30s); read the result with get_incident_analysis."""
    metadata = {k: v for k, v in {"namespace": namespace, "pod_name": pod_name}.items() if v}
    return _api(
        "POST",
        "/api/v1/incidents/",
        json={
            "title": title,
            "description": description or f"Incident for {service_name}",
            "severity": severity,
            "service_name": service_name,
            "alert_source": "mcp",
            "metadata": metadata,
        },
    )


# ── Prometheus ────────────────────────────────────────────────────────────────


@mcp.tool(annotations=READ_ONLY)
def query_prometheus(promql: str) -> Any:
    """Run an instant PromQL query. Returns up to 50 series."""
    try:
        response = httpx.get(f"{PROMETHEUS_URL}/api/v1/query", params={"query": promql}, timeout=10.0)
        data = response.json()
    except (httpx.HTTPError, ValueError) as e:
        return {"error": f"Prometheus unreachable at {PROMETHEUS_URL}: {e}"}
    if data.get("status") != "success":
        return {"error": data.get("error", "query failed")}
    series = data["data"]["result"]
    return {
        "query": promql,
        "series": len(series),
        "results": [{"metric": s.get("metric", {}), "value": s.get("value", [None, None])[1]} for s in series[:50]],
    }


# ── Kubernetes (read) ─────────────────────────────────────────────────────────


@mcp.tool(annotations=READ_ONLY)
def list_pods(namespace: str = "default", label_selector: str = "") -> Any:
    """Pods in a namespace with phase, readiness, restarts and crash reason."""
    def run(core_v1: Any, _: Any) -> Any:
        kwargs = {"label_selector": label_selector} if label_selector else {}
        return {"pods": [_pod_summary(p) for p in core_v1.list_namespaced_pod(namespace, **kwargs).items]}

    return _k8s_call(run)


@mcp.tool(annotations=READ_ONLY)
def get_pod_status(pod_name: str, namespace: str = "default") -> Any:
    """One pod's phase, readiness, restart count and crash reason."""
    return _k8s_call(lambda core_v1, _: _pod_summary(core_v1.read_namespaced_pod(pod_name, namespace)))


@mcp.tool(annotations=READ_ONLY)
def get_pod_logs(pod_name: str, namespace: str = "default", lines: int = 50, previous: bool = False) -> Any:
    """The last log lines of a pod. Set previous=true to read the crashed container."""
    def run(core_v1: Any, _: Any) -> Any:
        logs = core_v1.read_namespaced_pod_log(pod_name, namespace, tail_lines=lines, previous=previous)
        return {"pod": pod_name, "namespace": namespace, "previous": previous, "logs": logs}

    return _k8s_call(run)


@mcp.tool(annotations=READ_ONLY)
def get_pod_events(pod_name: str, namespace: str = "default") -> Any:
    """Events for a pod: scheduling failures, OOM kills, image pull errors, back-offs."""
    def run(core_v1: Any, _: Any) -> Any:
        events = core_v1.list_namespaced_event(namespace, field_selector=f"involvedObject.name={pod_name}")
        return {"events": [{"type": e.type, "reason": e.reason, "message": e.message, "count": e.count}
                           for e in events.items]}

    return _k8s_call(run)


@mcp.tool(annotations=READ_ONLY)
def get_namespace_events(namespace: str = "default", event_type: str = "Warning") -> Any:
    """Recent events in a namespace, filtered by type (Warning or Normal)."""
    def run(core_v1: Any, _: Any) -> Any:
        events = core_v1.list_namespaced_event(namespace)
        return {"events": [{"type": e.type, "reason": e.reason, "message": e.message,
                            "object": e.involved_object.name, "count": e.count}
                           for e in events.items if e.type == event_type]}

    return _k8s_call(run)


@mcp.tool(annotations=READ_ONLY)
def get_deployment_status(deployment_name: str, namespace: str = "default") -> Any:
    """Desired, ready, available and unavailable replica counts for a deployment."""
    def run(_: Any, apps_v1: Any) -> Any:
        d = apps_v1.read_namespaced_deployment(deployment_name, namespace)
        s = d.status
        return {"deployment": deployment_name, "namespace": namespace, "desired": d.spec.replicas or 0,
                "ready": s.ready_replicas or 0, "available": s.available_replicas or 0,
                "unavailable": s.unavailable_replicas or 0}

    return _k8s_call(run)


@mcp.tool(annotations=READ_ONLY)
def get_cluster_health() -> Any:
    """Per-namespace pod counts (running, pending, crashing) and the crashing pods."""
    def run(core_v1: Any, _: Any) -> Any:
        summary: dict[str, Any] = {}
        for pod in core_v1.list_pod_for_all_namespaces().items:
            p = _pod_summary(pod)
            ns = summary.setdefault(p["namespace"], {"running": 0, "pending": 0, "crashing": [], "total": 0})
            ns["total"] += 1
            if p["reason"] in CRASH_REASONS:
                ns["crashing"].append({k: p[k] for k in ("name", "reason", "restarts")})
            elif p["phase"] == "Running":
                ns["running"] += 1
            elif p["phase"] == "Pending":
                ns["pending"] += 1
        return {"namespaces": summary}

    return _k8s_call(run)


# ── Kubernetes (changes; off unless MCP_ALLOW_CLUSTER_CHANGES=true) ───────────


@mcp.tool(annotations=CHANGES_CLUSTER)
def restart_pod(pod_name: str, namespace: str = "default") -> Any:
    """Delete a pod so its controller reschedules it. Requires MCP_ALLOW_CLUSTER_CHANGES=true."""
    if blocked := _cluster_changes_blocked():
        return blocked

    def run(core_v1: Any, _: Any) -> Any:
        core_v1.delete_namespaced_pod(pod_name, namespace)
        return {"success": True, "message": f"Pod {pod_name} deleted; Kubernetes is rescheduling it"}

    return _k8s_call(run)


@mcp.tool(annotations=CHANGES_CLUSTER)
def scale_deployment(deployment_name: str, replicas: int, namespace: str = "default") -> Any:
    """Set a deployment's replica count. Requires MCP_ALLOW_CLUSTER_CHANGES=true."""
    if blocked := _cluster_changes_blocked():
        return blocked
    if not 0 <= replicas <= 50:
        return {"error": "replicas must be between 0 and 50"}

    def run(_: Any, apps_v1: Any) -> Any:
        apps_v1.patch_namespaced_deployment_scale(deployment_name, namespace, {"spec": {"replicas": replicas}})
        return {"success": True, "message": f"Deployment {deployment_name} scaled to {replicas} replicas"}

    return _k8s_call(run)


if __name__ == "__main__":
    mcp.run()
