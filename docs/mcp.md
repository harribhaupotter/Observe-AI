# MCP servers

Two servers let AI assistants (Claude Code, Claude Desktop, Cursor and other MCP clients) use Observe AI directly.

| Server | Protocol | Tools |
|---|---|---|
| AutoResolve: `AutoResolve/core_api/mcp_server.py` | Official MCP SDK (`FastMCP`), stdio | 15: incidents, Prometheus, Kubernetes |
| ObservaAI: `observaai/mcp_server/` | Line-delimited JSON-RPC over stdio (custom, MCP-style) | 7: PR analysis, Grafana provisioning, code review |

Tool names do not overlap, so both can be connected at once.

## AutoResolve server

```json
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
```

The server runs on the host and uses your kubeconfig (`KUBECONFIG`, `K8S_CONTEXT`) with TLS verification on. To reach the in-cluster Prometheus from the host, run `kubectl --context kind-oncall-test -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090`.

| Tool | Kind | What it does |
|---|---|---|
| `list_incidents` | read | Incidents, filtered by severity and status |
| `get_active_incidents` | read | Incidents that are not resolved yet |
| `get_incident` | read | One incident with its timeline |
| `get_incident_analysis` | read | The agent's analysis for an incident |
| `create_incident` | writes to AutoResolve | Open an incident (starts the agent if AI analysis is on) |
| `query_prometheus` | read | Instant PromQL query (up to 50 series) |
| `list_pods` | read | Pods in a namespace, optional label selector |
| `get_pod_status` | read | Phase, readiness, restart count and crash reason |
| `get_pod_logs` | read | Recent log lines, optionally from the previous container |
| `get_pod_events` | read | Events for one pod |
| `get_namespace_events` | read | Recent events in a namespace (default: warnings) |
| `get_deployment_status` | read | Desired, ready, available and unavailable replicas |
| `get_cluster_health` | read | Pod counts per namespace (running, pending, crashing) and the crashing pods |
| `restart_pod` | **changes the cluster** | Delete a pod so its controller recreates it |
| `scale_deployment` | **changes the cluster** | Set replicas (0 to 50) |

Every tool carries MCP annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`), so clients can ask for confirmation before the risky ones. `restart_pod` and `scale_deployment` also refuse to run unless the server is started with `MCP_ALLOW_CLUSTER_CHANGES=true`. This is separate from the AutoResolve agent's own YOLO mode.

## ObservaAI server

Run from the repository root with `python -m observaai.mcp_server.server`. Methods: `initialize`, `manifest/get`, `tools/list`, `tools/call`, `ping`.

| Tool | What it does |
|---|---|
| `analyze_pr_observability` | Gaps, suggested dashboards and alerts for a PR |
| `generate_dashboard_bundle` | Grafana dashboard and alert JSON for a PR (artifact, demo or real mode) |
| `provision_grafana_resources` | Create the dashboards and alert rules in Grafana |
| `get_pr_details` | PR metadata and changed files |
| `parse_comment_command` | Parse a `/observaai ...` comment |
| `search_repo_context` | Retrieve related code from the review agent's index |
| `review_pr` | Run the review agent on a PR |

The last two load `pr-review-rag-agent/src` at runtime and need its dependencies (`faiss-cpu`, `numpy`, `httpx`) and Gemini settings. Examples are in [observaai/mcp_server/README.md](../observaai/mcp_server/README.md).
