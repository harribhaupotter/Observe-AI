# AutoResolve

AutoResolve is an AI on-call agent for Kubernetes. When an alert arrives it:

1. **Investigates** the affected workload with real cluster and metrics data: pod status, logs, events, deployment state and Prometheus metrics.
2. **Asks Gemini** for a root cause, an impact assessment and recommended actions, grounded in that evidence.
3. **Recommends a fix**, or, with **elite mode (also known as YOLO mode)** switched on, **applies it** (restart a pod, scale a deployment, clean up logs, switch traffic) and checks that it worked.
4. **Reports** on a live dashboard, in Slack, and as a downloadable Markdown report.

YOLO mode is **off by default**: out of the box the agent only reads from the cluster and recommends.

## Contents

- [Architecture](#architecture)
- [Run it locally](#run-it-locally)
- [Sending incidents](#sending-incidents)
- [The dashboard](#the-dashboard)
- [Safety controls](#safety-controls)
- [MCP server](#mcp-server)
- [Configuration](#configuration)
- [Tests](#tests)
- [Project layout](#project-layout)

## Architecture

```mermaid
flowchart LR
  A[Alert source] -- "POST /api/v1/incidents/" --> API
  subgraph Docker Compose
    UI["Dashboard<br/>React + nginx :3000"] -- "/api (same origin)" --> API["core_api<br/>FastAPI :8000"]
    API --> DB[(PostgreSQL 16)]
    GF["Grafana :3001"]
  end
  API -- "Kubernetes API (TLS)" --> K8S[(kind cluster)]
  API -- PromQL --> P[(Prometheus<br/>in cluster)]
  API --> G[Gemini]
  API --> S[Slack]
  API -.-> L[Langfuse traces]
```

- **core_api** (`core_api/`) is a FastAPI service. Incidents, analyses and agent settings live in PostgreSQL. Analysis runs as a background task per incident and streams progress to the dashboard over Server-Sent Events.
- **dashboard** (`dashboard/`) is a React + Vite single-page app served by nginx, which also proxies `/api` to core_api so the browser talks to one origin.
- The API reaches the **kind** cluster over the shared `kind` Docker network using an internal kubeconfig, with TLS verification on, and reaches the in-cluster **Prometheus** through a NodePort.

More detail: [docs/architecture.md](../docs/architecture.md) and [docs/autoresolve-agent.md](../docs/autoresolve-agent.md).

## Run it locally

### Prerequisites

Docker with Compose, [kind](https://kind.sigs.k8s.io/), kubectl, [Helm](https://helm.sh/), and a [Gemini API key](https://aistudio.google.com/apikey).

### 1. Create the cluster and Prometheus

```bash
kind create cluster --name oncall-test

helm repo add prometheus-community https://prometheus-community.github.io/helm-charts
helm install prometheus prometheus-community/kube-prometheus-stack \
  --kube-context kind-oncall-test -n monitoring --create-namespace \
  --set grafana.enabled=false --set alertmanager.enabled=false \
  --set prometheus.service.type=NodePort --set prometheus.service.nodePort=30090
```

### 2. Give the API container access to the cluster

The API container joins kind's Docker network and addresses the control plane by its container name. `--internal` produces a kubeconfig that does exactly that, and the name is in the API server certificate, so TLS verification stays on.

```bash
cd AutoResolve
kind get kubeconfig --name oncall-test --internal > kubeconfig.internal.yaml
chmod 600 kubeconfig.internal.yaml     # contains client keys; gitignored
```

### 3. Configure and start

```bash
cp .env.example .env    # set POSTGRES_PASSWORD and GEMINI_API_KEY at minimum
docker compose up -d
```

| Service | URL |
|---|---|
| Dashboard | http://localhost:3000 |
| API and OpenAPI docs | http://localhost:8000/docs |
| Grafana | http://localhost:3001 |

All ports bind to `127.0.0.1` only. The compose file uses `core_api/Dockerfile.dev`, which mounts the source and reloads on change; `core_api/Dockerfile.prod` builds a production image (no reload, non-root user).

### 4. Break something

`simulate_incidents.sh` creates real failing workloads in the `oncall-demo` namespace and reports each one to the API:

```bash
./simulate_incidents.sh 4        # CrashLoopBackOff
./simulate_incidents.sh all      # all five scenarios
./simulate_incidents.sh status   # what is running
./simulate_incidents.sh clean    # remove the demo workloads
```

| # | Scenario | Agent strategy |
|---|---|---|
| 1 | High CPU | `cpu_high`: scale out |
| 2 | Disk full | `disk_full`: clean up old logs |
| 3 | API failure (HTTP 500s) | `api_failure`: switch traffic to a fallback |
| 4 | Service down (CrashLoopBackOff) | `crash`: restart the pod |
| 5 | Repeated failure | `escalation`: page a human in Slack |

Open the dashboard to watch the agent work in the live log.

## Sending incidents

Anything that can make an HTTP request can open an incident. This is the same endpoint Grafana or Prometheus Alertmanager webhooks, scripts or the dashboard use:

```bash
curl -X POST http://localhost:8000/api/v1/incidents/ \
  -H 'Content-Type: application/json' \
  -d '{
        "title": "checkout pods crash looping",
        "description": "CrashLoopBackOff on checkout",
        "severity": "critical",
        "service_name": "checkout",
        "alert_source": "prometheus",
        "metadata": {"namespace": "shop", "pod_name": "checkout-7c9f-abcde"}
      }'
```

`severity` is one of `low`, `medium`, `high`, `critical`. `metadata` is optional: without `pod_name` (or if that pod has since been replaced) the agent picks a pod in the namespace whose name starts with `service_name`, preferring one that is crashing; `cpu_percent`, `disk_percent`, `error_rate_percent`, `http_status`, `restart_count` and `auto_fix_attempts` steer the strategy when the cluster cannot say what is wrong. The full endpoint list is in [docs/api.md](../docs/api.md).

## The dashboard

| Page | What it is for |
|---|---|
| Overview | Open incidents, mean time to resolve, severity breakdown, live agent log, recent activity |
| Incidents | Filterable list (filters live in the URL), create an incident by hand |
| Incident | AI analysis with its source (Gemini or the rule-based fallback), recommended actions, the evidence gathered, live log for that incident, timeline, and the remediation actions: restart pod, scale deployment, share to Slack, download report, acknowledge, resolve, delete |
| Agent | AI analysis on/off, YOLO mode on/off, emergency stop, live agent log |
| Integrations | Live connection checks for Gemini, Kubernetes, Prometheus, Grafana, Slack and Langfuse |

Development: `cd dashboard && npm install && npm run dev` serves it on http://localhost:5173 and proxies `/api` to the API on port 8000.

## Safety controls

| Control | Where | Default | Effect |
|---|---|---|---|
| `AI_AGENT_ENABLED` | `.env` | `true` | Server-side kill switch. When `false`, incidents are stored but never analysed. |
| AI analysis toggle | Dashboard → Agent | on | Same, switchable at runtime; cannot override `AI_AGENT_ENABLED=false`. |
| **YOLO mode** (elite mode) | Dashboard → Agent | **off** | When off, the agent only recommends. When on, it applies fixes for crash, OOM, CPU, disk and API failures. Stored in PostgreSQL. |
| `K8S_ENABLE_DESTRUCTIVE_OPERATIONS` | `.env` | `true` in compose | Ceiling for every cluster change, automatic or manual. When `false`, nothing can change the cluster, whatever the dashboard says. |
| Emergency stop | Dashboard → Agent | n/a | Turns off AI analysis and YOLO mode at once. |

Escalation to Slack is a notification, not a change, so it happens whether or not YOLO mode is on. If the cluster cannot be reached, read-only tools fall back to simulated data, which is always labelled `simulated` in the evidence. Remediation tools never simulate: a fix that did not run is reported as failed.

## MCP server

`core_api/mcp_server.py` exposes AutoResolve to MCP clients (Claude Code, Claude Desktop, Cursor, ...) using the official MCP SDK: 15 tools for incidents, PromQL queries and Kubernetes. The two tools that change the cluster (`restart_pod`, `scale_deployment`) refuse to run unless the server is started with `MCP_ALLOW_CLUSTER_CHANGES=true`.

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

The MCP server runs on your machine, not in Docker. To reach Prometheus from the host, run `kubectl --context kind-oncall-test -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090`. The tool list is in [docs/mcp.md](../docs/mcp.md).

## Configuration

Settings come from `.env` (see [`.env.example`](.env.example)). The main ones:

| Variable | Purpose |
|---|---|
| `POSTGRES_PASSWORD` | Database password (required) |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | Gemini access; model defaults to `gemini-3.5-flash-lite` |
| `AI_AGENT_ENABLED` | Server-side kill switch for analysis |
| `K8S_ENABLE_DESTRUCTIVE_OPERATIONS` | Ceiling for cluster changes |
| `PROMETHEUS_URL` | Defaults to the kind NodePort, `http://oncall-test-control-plane:30090` |
| `DASHBOARD_URL`, `CORS_ORIGINS` | Links in Slack messages; browser origins allowed to call the API directly |
| `SLACK_ENABLED`, `SLACK_WEBHOOK_URL` or `SLACK_BOT_TOKEN` + `SLACK_CHANNEL_ID` | Slack notifications |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_BASE_URL` | Optional tracing of every Gemini call |

The analytics, monitoring, security and settings endpoints (`/api/v1/{analytics,monitoring,security,settings}`) return **sample data** for demos. Every response from them carries the header `X-Data-Source: demo`, and they are tagged "demo data" in the OpenAPI docs. The dashboard does not use them.

## Tests

From `core_api/`:

```bash
# Black-box API tests: drive the running stack over HTTP (start it first)
uv run --with pytest --with httpx pytest tests/blackbox -q

# MCP server contract: unique tool names, annotations, cluster changes blocked by default
uv run --with pytest pytest tests/test_mcp_server.py -q
```

The black-box suite creates low-severity incidents and deletes them afterwards; it skips itself if the API is not reachable. Point it elsewhere with `AUTORESOLVE_API_URL`.

From `dashboard/`: `npm run lint`, `npm run typecheck`, `npm test`, `npm run build`.

## Project layout

```
core_api/
  api_server.py            FastAPI app, middleware, router registration
  mcp_server.py            MCP server (official SDK)
  src/endpoints/routers/   incidents (agent logic), agent, agent_logs (SSE), dashboard,
                           integrations, and the demo-data routers
  src/core_services/       PostgreSQL access, agent settings, Slack notifier
  tests/                   black-box API tests and MCP contract tests
dashboard/                 React + Vite app, nginx config, Dockerfile
docker-compose.yml
simulate_incidents.sh
architecture.html          Interactive architecture diagram
```
