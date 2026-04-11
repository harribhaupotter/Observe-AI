#!/usr/bin/env python3
"""
AutoResolve MCP Server
─────────────────────
Exposes AutoResolve incident data and K8s/Prometheus tools via the
Model Context Protocol (JSON-RPC 2.0 over stdio).

IDE integration (Cursor / Windsurf / Claude Desktop):
  Add to your mcp settings:
  {
    "mcpServers": {
      "autoresolve": {
        "command": "python3",
        "args": ["/path/to/AutoResolve/mcp_server.py"],
        "env": {
          "AUTORESOLVE_API_URL": "http://localhost:8000"
        }
      }
    }
  }

Available tools:
  list_incidents          — list recent incidents (filter by severity/status)
  get_incident            — full details + AI analysis for one incident
  get_active_incidents    — only unresolved incidents right now
  get_incident_analysis   — deep AI analysis, strategy, MCP calls, verification
  query_prometheus        — run any PromQL query against the cluster
  get_pod_status          — K8s pod phase, restarts, ready state
  get_pod_logs            — fetch live pod logs from K8s
  list_pods               — list pods in a namespace
  trigger_incident        — create a test incident and watch AutoResolve resolve it
  get_cluster_health      — summary of all pods across namespaces
"""

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

API_URL = os.environ.get("AUTORESOLVE_API_URL", "http://localhost:8000").rstrip("/")
PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL", "http://localhost:9090")


# ── HTTP helpers ─────────────────────────────────────────────────────────────

def _get(path: str) -> Any:
    url = f"{API_URL}{path}"
    req = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}", "detail": e.read().decode()}
    except Exception as e:
        return {"error": str(e)}


def _post(path: str, body: dict) -> Any:
    url = f"{API_URL}{path}"
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}", "detail": e.read().decode()}
    except Exception as e:
        return {"error": str(e)}


def _promql(query: str) -> Any:
    import urllib.parse
    url = f"{PROMETHEUS_URL}/api/v1/query?query={urllib.parse.quote(query)}"
    req = urllib.request.Request(url)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode())
    except Exception as e:
        return {"error": str(e)}


# ── Tool implementations ──────────────────────────────────────────────────────

def list_incidents(severity: str = "", status: str = "", limit: int = 10) -> str:
    data = _get("/api/v1/incidents/")
    if "error" in data:
        return f"Error fetching incidents: {data['error']}"

    incidents = data.get("incidents", [])

    if severity:
        incidents = [i for i in incidents if i.get("severity", "").lower() == severity.lower()]
    if status:
        incidents = [i for i in incidents if i.get("status", "").lower() == status.lower()]

    incidents = incidents[:limit]
    if not incidents:
        return "No incidents found matching the criteria."

    lines = [f"Found {len(incidents)} incident(s):\n"]
    for inc in incidents:
        sev   = inc.get("severity", "?").upper()
        stat  = inc.get("status", "?")
        title = inc.get("title", "Untitled")
        svc   = inc.get("service_name", "unknown")
        iid   = inc.get("id", "")[:8]
        ts    = inc.get("created_at", "")[:19].replace("T", " ")
        lines.append(f"  [{sev}] [{stat}] {title}")
        lines.append(f"    Service: {svc}  |  ID: {iid}  |  At: {ts}")
    return "\n".join(lines)


def get_incident(incident_id: str) -> str:
    inc = _get(f"/api/v1/incidents/{incident_id}")
    if "error" in inc:
        return f"Error: {inc['error']}"

    analysis = _get(f"/api/v1/incidents/{incident_id}/analysis")

    lines = [
        f"═══ INCIDENT: {inc.get('title')} ═══",
        f"ID:        {inc.get('id')}",
        f"Severity:  {inc.get('severity', '').upper()}",
        f"Status:    {inc.get('status')}",
        f"Service:   {inc.get('service_name')}",
        f"Source:    {inc.get('alert_source')}",
        f"Created:   {str(inc.get('created_at', ''))[:19].replace('T', ' ')}",
        f"",
        f"Description: {inc.get('description', 'N/A')}",
    ]

    meta = inc.get("metadata", {})
    if meta:
        lines.append("\nMetadata:")
        for k, v in meta.items():
            lines.append(f"  {k}: {v}")

    actions = inc.get("actions_taken", [])
    if actions:
        lines.append("\nActions Taken:")
        for a in actions:
            lines.append(f"  • [{a.get('tool', '?')}] {a.get('message', '')}")
            ver = a.get("verification", {})
            if ver:
                icon = "✅" if ver.get("resolved") else "❌"
                lines.append(f"    {icon} Verification: {ver.get('summary', ver.get('output', ''))}")

    if analysis and "error" not in analysis:
        lines.append(f"\n─── AI Analysis ───")
        lines.append(f"Strategy:  {analysis.get('strategy', 'N/A')}")
        lines.append(f"Status:    {analysis.get('status', 'N/A')}")
        lines.append(f"\nSummary:\n{analysis.get('summary', 'N/A')}")

    return "\n".join(lines)


def get_active_incidents() -> str:
    data = _get("/api/v1/incidents/")
    if "error" in data:
        return f"Error: {data['error']}"

    active = [
        i for i in data.get("incidents", [])
        if i.get("status") not in ("resolved", "closed")
    ]

    if not active:
        return "✅ No active incidents — all clear."

    lines = [f"⚠️  {len(active)} active incident(s):\n"]
    for inc in active:
        sev   = inc.get("severity", "?").upper()
        title = inc.get("title", "Untitled")
        svc   = inc.get("service_name", "?")
        iid   = inc.get("id", "")[:8]
        ts    = str(inc.get("created_at", ""))[:19].replace("T", " ")
        lines.append(f"  [{sev}] {title}")
        lines.append(f"    Service: {svc}  |  ID: {iid}  |  Since: {ts}")
    return "\n".join(lines)


def get_incident_analysis(incident_id: str) -> str:
    data = _get(f"/api/v1/incidents/{incident_id}/analysis")
    if "error" in data:
        return f"Error: {data['error']}"
    if data.get("status") == "pending":
        return "Analysis is still running. Try again in a few seconds."

    lines = [
        f"═══ AI ANALYSIS ═══",
        f"Status:    {data.get('status')}",
        f"Strategy:  {data.get('strategy', 'N/A')}",
        f"",
        f"SUMMARY",
        data.get("summary", "N/A"),
        f"",
        f"FULL ANALYSIS",
        data.get("analysis", "N/A"),
    ]

    mcp_calls = data.get("mcp_calls", [])
    if mcp_calls:
        lines.append(f"\nMCP TOOLS EXECUTED ({len(mcp_calls)}):")
        for call in mcp_calls:
            tool   = call.get("tool", "?")
            dur    = call.get("duration_ms", 0)
            source = call.get("result", {}).get("source", "?")
            lines.append(f"  • {tool}  [{source}]  {dur}ms")

    actions = data.get("actions_taken", [])
    if actions:
        lines.append(f"\nAUTO-FIX ACTIONS:")
        for a in actions:
            lines.append(f"  • [{a.get('tool')}] {a.get('message', '')}")
            ver = a.get("verification", {})
            if ver:
                icon = "✅" if ver.get("resolved") else "❌"
                cmd  = ver.get("command", "")
                summ = ver.get("summary", ver.get("output", ""))
                if cmd:
                    lines.append(f"    Command: {cmd}")
                lines.append(f"    {icon} {summ}")

    return "\n".join(lines)


def query_prometheus(promql: str) -> str:
    data = _promql(promql)
    if "error" in data:
        return f"Prometheus error: {data['error']}"

    result = data.get("data", {}).get("result", [])
    if not result:
        return f"No data returned for query: {promql}"

    lines = [f"PromQL: {promql}", f"Results ({len(result)} series):\n"]
    for r in result[:20]:
        metric = r.get("metric", {})
        value  = r.get("value", [None, "N/A"])
        label_str = ", ".join(f'{k}="{v}"' for k, v in metric.items() if k != "__name__")
        lines.append(f"  {metric.get('__name__', 'metric')}{{{label_str}}} = {value[1]}")
    return "\n".join(lines)


def get_pod_status(pod_name: str, namespace: str = "default") -> str:
    data = _get(f"/api/v1/kubernetes/pods/{pod_name}?namespace={namespace}")
    if "error" in data:
        return f"Error fetching pod: {data['error']}"

    lines = [
        f"Pod: {pod_name}",
        f"Namespace:  {namespace}",
        f"Phase:      {data.get('phase', 'N/A')}",
        f"Ready:      {data.get('ready', 'N/A')}",
        f"Restarts:   {data.get('restart_count', 0)}",
        f"Node:       {data.get('node', 'N/A')}",
        f"Reason:     {data.get('reason') or 'None'}",
        f"Source:     {data.get('source', 'N/A')}",
    ]
    return "\n".join(lines)


def get_pod_logs(pod_name: str, namespace: str = "default", previous: bool = False) -> str:
    prev_param = "true" if previous else "false"
    data = _get(f"/api/v1/kubernetes/pods/{pod_name}/logs?namespace={namespace}&previous={prev_param}")
    if "error" in data:
        return f"Error fetching logs: {data['error']}"

    logs = data.get("logs", "No logs available")
    source = data.get("source", "unknown")
    return f"[Pod: {pod_name} | Namespace: {namespace} | Source: {source}]\n\n{logs}"


def list_pods(namespace: str = "default") -> str:
    data = _get(f"/api/v1/kubernetes/pods?namespace={namespace}")
    if "error" in data:
        return f"Error: {data['error']}"

    pods = data.get("pods", [])
    if not pods:
        return f"No pods found in namespace '{namespace}'."

    lines = [f"Pods in '{namespace}' ({len(pods)} total):\n"]
    for p in pods:
        name     = p.get("name", "?")
        phase    = p.get("phase", "?")
        ready    = "✅" if p.get("ready") else "❌"
        restarts = p.get("restart_count", 0)
        reason   = f" [{p['reason']}]" if p.get("reason") else ""
        lines.append(f"  {ready} {name}")
        lines.append(f"     Phase: {phase}  Restarts: {restarts}{reason}")
    return "\n".join(lines)


def trigger_incident(
    title: str,
    service_name: str,
    severity: str = "high",
    description: str = "",
    alert_source: str = "manual"
) -> str:
    body = {
        "title": title,
        "description": description or f"Manually triggered incident for {service_name}",
        "severity": severity,
        "service_name": service_name,
        "alert_source": alert_source,
        "metadata": {}
    }
    data = _post("/api/v1/incidents/", body)
    if "error" in data:
        return f"Error creating incident: {data['error']}"

    iid = data.get("id", "")
    return (
        f"✅ Incident created: {iid}\n"
        f"Title:    {data.get('title')}\n"
        f"Severity: {data.get('severity', '').upper()}\n"
        f"Status:   {data.get('status')}\n"
        f"\nAI analysis is running in the background (~30s).\n"
        f"Use get_incident_analysis with ID '{iid}' to see results."
    )


def get_cluster_health() -> str:
    namespaces = ["default", "monitoring", "kube-system"]
    lines = ["═══ CLUSTER HEALTH ═══\n"]
    for ns in namespaces:
        data = _get(f"/api/v1/kubernetes/pods?namespace={ns}")
        if "error" in data:
            lines.append(f"[{ns}] Error: {data['error']}")
            continue
        pods = data.get("pods", [])
        if not pods:
            continue
        running  = sum(1 for p in pods if p.get("phase") == "Running")
        crashing = sum(1 for p in pods if p.get("reason") in ("CrashLoopBackOff", "OOMKilled", "Error"))
        pending  = sum(1 for p in pods if p.get("phase") == "Pending")
        icon     = "✅" if crashing == 0 else "🔴"
        lines.append(f"{icon} namespace/{ns}  —  {running} running, {crashing} crashing, {pending} pending")
        if crashing > 0:
            for p in pods:
                if p.get("reason") in ("CrashLoopBackOff", "OOMKilled", "Error"):
                    lines.append(f"     ⚠️  {p['name']} [{p['reason']}] restarts={p.get('restart_count',0)}")
    return "\n".join(lines)


# ── Tool registry ─────────────────────────────────────────────────────────────

TOOLS = [
    {
        "name": "list_incidents",
        "description": "List recent AutoResolve incidents. Optionally filter by severity (critical/high/medium/low) or status (triggered/resolved). Returns title, service, severity, status, ID.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "severity": {"type": "string", "description": "Filter by severity: critical, high, medium, low"},
                "status":   {"type": "string", "description": "Filter by status: triggered, resolved"},
                "limit":    {"type": "integer", "description": "Max incidents to return (default 10)"}
            }
        }
    },
    {
        "name": "get_incident",
        "description": "Get full details of a specific incident including description, metadata, actions taken, verification results, and AI analysis summary.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "incident_id": {"type": "string", "description": "Full incident UUID or first 8 chars"}
            },
            "required": ["incident_id"]
        }
    },
    {
        "name": "get_active_incidents",
        "description": "List all currently active (unresolved) incidents. Useful to check current system health at a glance.",
        "inputSchema": {"type": "object", "properties": {}}
    },
    {
        "name": "get_incident_analysis",
        "description": "Get the deep AI analysis for an incident: strategy used, full Gemini RCA, all MCP tool calls with results, auto-fix actions and their verification outcomes.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "incident_id": {"type": "string", "description": "Full incident UUID"}
            },
            "required": ["incident_id"]
        }
    },
    {
        "name": "query_prometheus",
        "description": "Run any PromQL query against the Prometheus instance monitoring the cluster. Use this to check CPU, memory, disk, restart counts, error rates etc.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "promql": {"type": "string", "description": "PromQL expression e.g. container_cpu_usage_seconds_total{namespace='default'}"}
            },
            "required": ["promql"]
        }
    },
    {
        "name": "get_pod_status",
        "description": "Get real-time Kubernetes pod status: phase (Running/Pending/Failed), ready state, restart count, node, failure reason.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pod_name":  {"type": "string", "description": "Full pod name e.g. cpu-demo-6bcb98577-44jgd"},
                "namespace": {"type": "string", "description": "Kubernetes namespace (default: default)"}
            },
            "required": ["pod_name"]
        }
    },
    {
        "name": "get_pod_logs",
        "description": "Fetch live logs from a Kubernetes pod. Set previous=true to get logs from the previous crashed container.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pod_name":  {"type": "string", "description": "Pod name"},
                "namespace": {"type": "string", "description": "Kubernetes namespace (default: default)"},
                "previous":  {"type": "boolean", "description": "Get logs from previous crashed container"}
            },
            "required": ["pod_name"]
        }
    },
    {
        "name": "list_pods",
        "description": "List all pods in a Kubernetes namespace with their status, restart counts, and any failure reasons.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "namespace": {"type": "string", "description": "Kubernetes namespace (default: default)"}
            }
        }
    },
    {
        "name": "trigger_incident",
        "description": "Create a test incident and let AutoResolve's AI agent analyse and auto-fix it. Use to demonstrate or test the system.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "title":        {"type": "string", "description": "Incident title"},
                "service_name": {"type": "string", "description": "Affected service name"},
                "severity":     {"type": "string", "description": "critical / high / medium / low"},
                "description":  {"type": "string", "description": "Optional description"},
                "alert_source": {"type": "string", "description": "Source of alert e.g. grafana, prometheus"}
            },
            "required": ["title", "service_name"]
        }
    },
    {
        "name": "get_cluster_health",
        "description": "Get a health summary of the entire Kubernetes cluster: running vs crashing vs pending pods across all namespaces. Good first question to ask.",
        "inputSchema": {"type": "object", "properties": {}}
    }
]


# ── Tool dispatcher ───────────────────────────────────────────────────────────

def call_tool(name: str, args: dict) -> str:
    if name == "list_incidents":
        return list_incidents(
            severity=args.get("severity", ""),
            status=args.get("status", ""),
            limit=int(args.get("limit", 10))
        )
    elif name == "get_incident":
        return get_incident(args["incident_id"])
    elif name == "get_active_incidents":
        return get_active_incidents()
    elif name == "get_incident_analysis":
        return get_incident_analysis(args["incident_id"])
    elif name == "query_prometheus":
        return query_prometheus(args["promql"])
    elif name == "get_pod_status":
        return get_pod_status(args["pod_name"], args.get("namespace", "default"))
    elif name == "get_pod_logs":
        return get_pod_logs(args["pod_name"], args.get("namespace", "default"), args.get("previous", False))
    elif name == "list_pods":
        return list_pods(args.get("namespace", "default"))
    elif name == "trigger_incident":
        return trigger_incident(
            title=args["title"],
            service_name=args["service_name"],
            severity=args.get("severity", "high"),
            description=args.get("description", ""),
            alert_source=args.get("alert_source", "manual")
        )
    elif name == "get_cluster_health":
        return get_cluster_health()
    else:
        return f"Unknown tool: {name}"


# ── MCP JSON-RPC server (stdio) ───────────────────────────────────────────────

def send(obj: dict):
    line = json.dumps(obj)
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def handle(req: dict) -> dict | None:
    method = req.get("method", "")
    rid    = req.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0", "id": rid,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "autoresolve", "version": "1.0.0"}
            }
        }

    if method == "notifications/initialized":
        return None

    if method == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}

    if method == "tools/list":
        return {
            "jsonrpc": "2.0", "id": rid,
            "result": {"tools": TOOLS}
        }

    if method == "tools/call":
        params = req.get("params", {})
        name   = params.get("name", "")
        args   = params.get("arguments", {})
        try:
            text = call_tool(name, args)
        except Exception as e:
            text = f"Tool error: {e}"
        return {
            "jsonrpc": "2.0", "id": rid,
            "result": {
                "content": [{"type": "text", "text": text}],
                "isError": False
            }
        }

    if rid is not None:
        return {
            "jsonrpc": "2.0", "id": rid,
            "error": {"code": -32601, "message": f"Method not found: {method}"}
        }
    return None


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle(req)
        if resp is not None:
            send(resp)


if __name__ == "__main__":
    main()
