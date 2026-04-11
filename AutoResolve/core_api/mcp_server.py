"""
AutoResolve MCP Server — exposes Kubernetes tools for Claude Desktop, Cursor, etc.

Run via stdio (for IDE/Claude Desktop integration):
    uv run python mcp_server.py

Configure in Claude Desktop (~/.config/claude/claude_desktop_config.json):
    {
      "mcpServers": {
        "autoresolve-k8s": {
          "command": "uv",
          "args": ["run", "python", "/path/to/core_api/mcp_server.py"],
          "env": { "KUBECONFIG": "/Users/<you>/.kube/config" }
        }
      }
    }
"""

import asyncio
import json
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp import types


server = Server("autoresolve-k8s")


# ── Tool definitions ──────────────────────────────────────────────────────────

@server.list_tools()
async def list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="get_pod_status",
            description="Get the current status of a Kubernetes pod — phase, ready state, restart count, crash reason.",
            inputSchema={
                "type": "object",
                "properties": {
                    "pod_name":  {"type": "string", "description": "Pod name"},
                    "namespace": {"type": "string", "description": "Kubernetes namespace", "default": "default"},
                },
                "required": ["pod_name"],
            },
        ),
        types.Tool(
            name="get_pod_logs",
            description="Fetch the last N log lines from a Kubernetes pod (tries previous container first for crash analysis).",
            inputSchema={
                "type": "object",
                "properties": {
                    "pod_name":  {"type": "string"},
                    "namespace": {"type": "string", "default": "default"},
                    "lines":     {"type": "integer", "description": "Number of log lines", "default": 50},
                },
                "required": ["pod_name"],
            },
        ),
        types.Tool(
            name="get_pod_events",
            description="Get Kubernetes events for a pod — scheduling failures, OOMKills, image pull errors, backoffs.",
            inputSchema={
                "type": "object",
                "properties": {
                    "pod_name":  {"type": "string"},
                    "namespace": {"type": "string", "default": "default"},
                },
                "required": ["pod_name"],
            },
        ),
        types.Tool(
            name="get_deployment_status",
            description="Get deployment replica status — desired, ready, available, unavailable counts.",
            inputSchema={
                "type": "object",
                "properties": {
                    "deployment_name": {"type": "string"},
                    "namespace":       {"type": "string", "default": "default"},
                },
                "required": ["deployment_name"],
            },
        ),
        types.Tool(
            name="list_pods",
            description="List all pods in a namespace with their status.",
            inputSchema={
                "type": "object",
                "properties": {
                    "namespace": {"type": "string", "default": "default"},
                    "label_selector": {"type": "string", "description": "Optional label selector e.g. app=nginx"},
                },
            },
        ),
        types.Tool(
            name="restart_pod",
            description="Restart a pod by deleting it — Kubernetes will reschedule it automatically. Use for CrashLoopBackOff or OOMKilled pods.",
            inputSchema={
                "type": "object",
                "properties": {
                    "pod_name":  {"type": "string"},
                    "namespace": {"type": "string", "default": "default"},
                },
                "required": ["pod_name"],
            },
        ),
        types.Tool(
            name="scale_deployment",
            description="Scale a Kubernetes deployment to a specified number of replicas.",
            inputSchema={
                "type": "object",
                "properties": {
                    "deployment_name": {"type": "string"},
                    "namespace":       {"type": "string", "default": "default"},
                    "replicas":        {"type": "integer", "description": "Target replica count"},
                },
                "required": ["deployment_name", "replicas"],
            },
        ),
        types.Tool(
            name="get_namespace_events",
            description="Get all recent warning events in a namespace to identify cluster-wide issues.",
            inputSchema={
                "type": "object",
                "properties": {
                    "namespace": {"type": "string", "default": "default"},
                    "event_type": {"type": "string", "description": "Filter by type: Warning or Normal", "default": "Warning"},
                },
            },
        ),
    ]


# ── K8s client helper ─────────────────────────────────────────────────────────

def _get_k8s_clients():
    from kubernetes import client as k8s_client, config as k8s_config
    k8s_config.load_kube_config()
    cfg = k8s_client.Configuration.get_default_copy()
    cfg.host = cfg.host.replace("127.0.0.1", "host.docker.internal")
    cfg.verify_ssl = False
    api = k8s_client.ApiClient(cfg)
    return k8s_client.CoreV1Api(api), k8s_client.AppsV1Api(api)


# ── Tool call handler ─────────────────────────────────────────────────────────

@server.call_tool()
async def call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(None, _execute_tool, name, arguments)
    return [types.TextContent(type="text", text=json.dumps(result, indent=2))]


def _execute_tool(name: str, args: dict) -> dict:
    try:
        core_v1, apps_v1 = _get_k8s_clients()
    except Exception as e:
        return {"error": f"K8s connection failed: {e}"}

    pod  = args.get("pod_name", "")
    ns   = args.get("namespace", "default")
    dep  = args.get("deployment_name", "")
    lines = args.get("lines", 50)

    try:
        if name == "get_pod_status":
            p = core_v1.read_namespaced_pod(name=pod, namespace=ns)
            cs = p.status.container_statuses[0] if p.status.container_statuses else None
            reason, exit_code, restart_count = "", 0, 0
            if cs:
                restart_count = cs.restart_count
                if cs.state.waiting:
                    reason = cs.state.waiting.reason or ""
                elif cs.state.terminated:
                    reason = cs.state.terminated.reason or ""
                    exit_code = cs.state.terminated.exit_code or 0
            return {
                "pod": pod, "namespace": ns,
                "phase": p.status.phase or "Unknown",
                "ready": cs.ready if cs else False,
                "restart_count": restart_count,
                "reason": reason,
                "exit_code": exit_code,
                "node": p.spec.node_name or "unknown",
            }

        if name == "get_pod_logs":
            logs = None
            error_msg = None
            try:
                logs = core_v1.read_namespaced_pod_log(name=pod, namespace=ns, tail_lines=lines, previous=True)
            except Exception as e:
                error_msg = str(e)
            if not logs:
                try:
                    logs = core_v1.read_namespaced_pod_log(name=pod, namespace=ns, tail_lines=lines)
                except Exception as e:
                    error_msg = str(e)
            return {"logs": logs or f"(no logs — {error_msg})", "lines": lines}

        if name == "get_pod_events":
            evts = core_v1.list_namespaced_event(namespace=ns, field_selector=f"involvedObject.name={pod}")
            return {
                "events": [
                    {"type": e.type, "reason": e.reason, "message": e.message, "count": e.count}
                    for e in evts.items
                ]
            }

        if name == "get_deployment_status":
            d = apps_v1.read_namespaced_deployment(name=dep, namespace=ns)
            s = d.status
            return {
                "deployment": dep, "namespace": ns,
                "desired": d.spec.replicas or 0,
                "ready": s.ready_replicas or 0,
                "available": s.available_replicas or 0,
                "unavailable": s.unavailable_replicas or 0,
                "strategy": d.spec.strategy.type if d.spec.strategy else "RollingUpdate",
            }

        if name == "list_pods":
            label = args.get("label_selector")
            kwargs = {"namespace": ns}
            if label:
                kwargs["label_selector"] = label
            pods = core_v1.list_namespaced_pod(**kwargs)
            return {
                "pods": [
                    {
                        "name": p.metadata.name,
                        "phase": p.status.phase,
                        "ready": all(cs.ready for cs in (p.status.container_statuses or [])),
                        "restarts": sum(cs.restart_count for cs in (p.status.container_statuses or [])),
                        "node": p.spec.node_name,
                    }
                    for p in pods.items
                ]
            }

        if name == "restart_pod":
            core_v1.delete_namespaced_pod(name=pod, namespace=ns)
            return {
                "success": True,
                "message": f"Pod {pod} deleted — Kubernetes is rescheduling",
                "expected_recovery_time": "30-60 seconds",
            }

        if name == "scale_deployment":
            replicas = args.get("replicas", 1)
            apps_v1.patch_namespaced_deployment_scale(
                name=dep, namespace=ns, body={"spec": {"replicas": replicas}}
            )
            return {"success": True, "message": f"Deployment {dep} scaled to {replicas} replicas"}

        if name == "get_namespace_events":
            event_type = args.get("event_type", "Warning")
            evts = core_v1.list_namespaced_event(namespace=ns)
            return {
                "events": [
                    {"type": e.type, "reason": e.reason, "message": e.message,
                     "object": e.involved_object.name, "count": e.count}
                    for e in evts.items if e.type == event_type
                ]
            }

        return {"error": f"Unknown tool: {name}"}

    except Exception as e:
        return {"error": str(e)}


# ── Entry point ───────────────────────────────────────────────────────────────

async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
