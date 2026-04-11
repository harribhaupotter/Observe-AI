# AutoResolve — Full Context for AI Agents

> Drop this file into any AI coding session. It captures every decision, change, quirk and gotcha from the development history so you don't have to rediscover them.

---

## 1. What This Project Is

**AutoResolve** is an AI-powered incident response platform. When a Kubernetes pod crashes, uses too much memory, or a service goes down, the system:

1. Receives an incident via HTTP POST to its API
2. Runs a set of MCP investigation tools (real kubectl / Prometheus queries)
3. Picks a remediation strategy based on what it finds
4. Executes a fix automatically (restart pod, scale deployment, clean logs, escalate to Slack)
5. Calls Google Gemini to produce a structured analysis with root cause, confidence score, and recommended actions
6. Streams real-time logs to the frontend via SSE

**This is a Cummins Hackathon project.** It is NOT a SaaS product. There are no teams, no billing, no multi-tenancy. One user, one stack.

---

## 2. Tech Stack

| Layer | Technology |
|---|---|
| AI Model | Google Gemini 2.5 Flash (`gemini-2.5-flash`) |
| Backend API | FastAPI (Python 3.12, `uv` package manager) |
| Frontend | Next.js 15 (App Router, TypeScript, Tailwind, shadcn/ui) |
| Database | PostgreSQL 16 (Drizzle ORM on the frontend side) |
| K8s Cluster | `kind` cluster named `kind-oncall-test` |
| Monitoring | Grafana + Prometheus (port-forwarded from kind cluster) |
| Observability | Langfuse (optional tracing) |
| Notifications | Slack webhook / bot token |
| Container | Docker Compose (6 services) |
| Reverse proxy | nginx (ports 80/443) |

**NOT used:** Anthropic/Claude API (was removed — Gemini replaced it), PagerDuty (was removed — direct API posting only), Firebase auth (was removed — Authentik reverse proxy handles auth).

---

## 3. Repository Layout

```
AutoResolve/
├── docker-compose.yml          ← 6-service stack definition
├── .env.example                ← root env vars (copy to .env)
├── nginx.conf                  ← reverse proxy config
├── simulate_incidents.sh       ← Full K8s simulator (real cluster, 5 scenarios)
├── test_5_scenarios.py         ← Quick Python simulator (no cluster needed, fires all 5 at once)
├── CONTEXT.md                  ← this file
│
├── core_api/                   ← FastAPI backend
│   ├── Dockerfile.dev
│   ├── pyproject.toml          ← uv dependencies
│   ├── api_server.py           ← uvicorn entry point
│   └── src/
│       ├── settings.py         ← ALL env var config (Pydantic BaseSettings)
│       ├── telemetry.py        ← Prometheus metrics
│       ├── endpoints/
│       │   ├── routers/
│       │   │   ├── incidents.py    ← THE most important file (3000+ lines)
│       │   │   ├── agent.py        ← AI agent config + mode endpoints
│       │   │   ├── settings.py     ← GET/PUT /settings/*
│       │   │   └── dashboard.py    ← metrics aggregation
│       │   ├── schemas.py          ← Pydantic models (AIMode enum lives here)
│       │   └── log_streaming.py    ← SSE log stream manager
│       └── core_services/
│           ├── anomaly_manager.py  ← incident CRUD
│           └── slack_notifier.py   ← Slack integration
│
└── web_ui/                     ← Next.js frontend
    ├── Dockerfile.dev
    ├── next.config.ts          ← API proxy rewrites
    ├── app/
    │   └── (dashboard)/
    │       ├── dashboard/      ← main dashboard page
    │       ├── incidents/      ← incident list + [id] detail page
    │       ├── ai-control/     ← AI mode toggle + config
    │       └── settings/       ← settings page
    ├── components/
    │   ├── navigation.tsx      ← top nav
    │   └── incidents/
    │       ├── incident-ai-analysis.tsx  ← investigation timeline UI
    │       └── agent-status-panel.tsx
    └── lib/
        ├── api-client.ts       ← all API calls (singleton APIClient class)
        ├── types.ts            ← TypeScript types
        └── db/schema.ts        ← Drizzle schema
```

---

## 4. Running the Project

### Prerequisites

```bash
# Required tools
docker          # Docker Desktop or Engine
docker compose  # v2 (built into Docker Desktop)
kubectl         # Kubernetes CLI
kind            # Kubernetes IN Docker — https://kind.sigs.k8s.io
```

### Step 1 — Create the kind cluster

```bash
# Create cluster (only needed once)
kind create cluster --name oncall-test

# Verify
kubectl config get-contexts
# Should show: kind-oncall-test

# Pre-pull images the simulator needs (avoids timeouts)
docker pull busybox:latest
docker pull polinux/stress
docker pull nginx:1.21
kind load docker-image busybox:latest --name oncall-test
kind load docker-image polinux/stress --name oncall-test
kind load docker-image nginx:1.21 --name oncall-test
```

### Step 2 — Set up environment

```bash
cd AutoResolve
cp .env.example .env
```

Edit `.env` and fill in:

```env
POSTGRES_PASSWORD=your-secure-password-min-32-chars
GEMINI_API_KEY=your-gemini-api-key          # Required — this drives all AI analysis
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/...   # Optional
SLACK_BOT_TOKEN=xoxb-...                    # Optional (needed for escalation)
SLACK_CHANNEL_ID=C0XXXXXXXXX               # Optional
LANGFUSE_SECRET_KEY=                        # Optional (tracing)
LANGFUSE_PUBLIC_KEY=                        # Optional (tracing)
```

**GEMINI_API_KEY is the only hard requirement.** Everything else is optional.

### Step 3 — Start the stack

```bash
docker compose up -d

# Watch logs
docker compose logs -f core_api
docker compose logs -f web_ui
```

Services:
| Service | URL | Notes |
|---|---|---|
| Frontend (web_ui) | http://localhost:3000 | Main dashboard |
| Backend API | http://localhost:8000 | Direct API access |
| API Docs | http://localhost:8000/docs | Swagger UI |
| Grafana | http://localhost:3001 | admin / autoresolve_dev |
| Health check | http://localhost:8000/health | Returns `{"status":"healthy"}` |

### Step 4 — Forward Prometheus (for real metrics)

```bash
# Port-forward Prometheus from the kind cluster to host:9090
# This lets core_api query real pod metrics
kubectl --context kind-oncall-test -n monitoring port-forward svc/prometheus-kube-prometheus-prometheus 9090:9090 &
```

If Prometheus isn't installed in the cluster, metrics tools fall back to simulated data automatically — incidents still work.

### Rebuild after code changes

```bash
# Rebuild a single service
docker compose build core_api && docker compose up -d core_api

# Rebuild frontend
docker compose build web_ui && docker compose up -d web_ui

# Rebuild everything
docker compose build && docker compose up -d
```

---

## 5. Simulating Incidents

There are **two ways** to simulate incidents, depending on whether you have the kind cluster running:

| Method | File | Needs cluster? | What it does |
|---|---|---|---|
| Python script | `test_5_scenarios.py` | No | Fires all 5 incidents directly at the API. Fastest way to demo. |
| Shell script | `simulate_incidents.sh` | Yes (`kind-oncall-test`) | Injects real K8s failures, waits for pod state, then posts. Full end-to-end. |

---

### Option A — Python Script (quickest, no cluster needed)

**File:** `test_5_scenarios.py` — 117 lines, zero dependencies (stdlib only).

```bash
# Make sure the stack is running first
docker compose up -d

# Fire all 5 scenarios
python3 test_5_scenarios.py
```

**Output:**
```
Triggering Scenario: High CPU
  ✅ Created Incident ID: abc-123
Triggering Scenario: Disk Full
  ✅ Created Incident ID: def-456
...
All incidents triggered.
```

Each incident is created with a 2-second gap. All 5 fire and the AI agent picks them up immediately. Open `http://localhost:3000/incidents` to watch results.

**What the 5 scenarios post:**

| Scenario | Strategy selected | Key metadata |
|---|---|---|
| High CPU | `cpu_high` | `cpu_percent: 95`, pod: `cpu-demo-6bcb98577-44jgd` |
| Disk Full | `disk_full` | `disk_percent: 97`, pod: `disk-demo-7d568c4ffb-gpwrq` |
| API Failure | `api_failure` | `http_status: 500`, `error_rate_percent: 25`, `fallback_service: api-demo-fallback` |
| Service Down (CrashLoop) | `crash` | `restart_count: 5`, pod: `svc-demo-77bdd975fb-wc4sj` |
| Repeated Failure | `escalation` | `restart_count: 12`, `auto_fix_attempts: 3`, pod: `esc-demo-77d4988ccb-fx4cv` |

**Important:** The pod names in `test_5_scenarios.py` (e.g. `cpu-demo-6bcb98577-44jgd`) are **hardcoded fake pod names**. They look real but don't exist in the cluster. The backend detects this, falls back to metadata-aware simulation for all K8s API calls, and still produces a full realistic analysis. This is intentional — it means the Python script works with or without a cluster.

The `namespace: default` in all 5 scenarios is also hardcoded. If you want real K8s data, change the pod names to real running pods and namespace to match.

---

### Option B — Shell Script (`simulate_incidents.sh`) — Real cluster, real failures

The `simulate_incidents.sh` script is the full end-to-end test. It injects real Kubernetes failures into the kind cluster and posts incidents directly to the API.

#### kind cluster setup (one-time)

```bash
# Install kind if not already installed
brew install kind       # macOS
# or: go install sigs.k8s.io/kind@latest

# Create the cluster — name MUST be oncall-test (script defaults to kind-oncall-test context)
kind create cluster --name oncall-test

# Verify the context was added to kubeconfig
kubectl config get-contexts
# Should include a row: kind-oncall-test

# Create the namespace used by the simulator
kubectl --context kind-oncall-test create namespace oncall-demo

# Pre-pull the 3 images the simulator uses and load them into the cluster
# (avoids ImagePullBackOff during demo — these are used by scenarios 1,2,3,4,5)
docker pull busybox:latest
docker pull polinux/stress
docker pull nginx:1.21

kind load docker-image busybox:latest  --name oncall-test
kind load docker-image polinux/stress  --name oncall-test
kind load docker-image nginx:1.21      --name oncall-test

# Verify images are loaded
docker exec oncall-test-control-plane crictl images | grep -E "busybox|stress|nginx"
```

#### Running the simulator

```bash
# Make executable (first time only)
chmod +x simulate_incidents.sh

# Run a specific scenario
./simulate_incidents.sh 1    # CrashLoopBackOff
./simulate_incidents.sh 2    # OOMKilled
./simulate_incidents.sh 3    # ImagePullBackOff
./simulate_incidents.sh 4    # Service Down (0 replicas)
./simulate_incidents.sh 5    # Repeated Failure → Escalation

# Run all 5 sequentially
./simulate_incidents.sh all

# Run a random scenario
./simulate_incidents.sh random

# Clean up all simulated deployments from the cluster
./simulate_incidents.sh clean

# See cluster state + recent incidents
./simulate_incidents.sh status
```

**Environment overrides:**

```bash
NAMESPACE=my-ns KUBECONTEXT=kind-my-cluster AUTOSOLVE_API=http://localhost:8000 ./simulate_incidents.sh 1
```

### What each scenario does

These now match `test_5_scenarios.py` exactly — same titles, descriptions, service names, severity, alert_source, and metadata fields. The shell script sets the same metadata but uses a **real pod name** read from kubectl instead of the hardcoded fake names in the Python script.

#### Scenario 1 — High CPU (`cpu-demo`)
- Deploys `polinux/stress` with `--cpu 4` and a 100m CPU limit (guaranteed throttling)
- Waits for pod to reach `Running` phase using `wait_for_running`
- Posts with `cpu_percent: 95`
- **Expected agent action:** `scale_deployment` (adds replicas to spread CPU load); also checks `get_hpa_status` and `get_resource_limits`
- **Strategy selected:** `cpu_high`

#### Scenario 2 — Disk Full (`disk-demo`)
- Deploys `busybox` that runs `dd if=/dev/zero of=/tmp/bigfile bs=1M count=400` then sleeps
- Pod is `Running` — disk fill happens inside the container's `/tmp`
- Posts with `disk_percent: 97`
- **Expected agent action:** `cleanup_logs` (deletes `*.log` files older than 60 min and files >5MB)
- **Strategy selected:** `disk_full`

#### Scenario 3 — API Failure (`api-demo`)
- Deploys `nginx:1.21` with a readiness probe hitting `/status-500` (nginx returns 404 → probe fails repeatedly)
- Also deploys `api-demo-fallback` (healthy nginx) and a `Service` pointing at the broken primary
- Waits 15s for readiness probe `Unhealthy` events to accumulate in K8s
- Posts with `http_status: 500`, `error_rate_percent: 25`, `fallback_service: api-demo-fallback`
- **Expected agent action:** `switch_to_fallback` (patches Service selector to point at `api-demo-fallback`)
- **Strategy selected:** `api_failure`

#### Scenario 4 — Service Down / CrashLoopBackOff (`svc-demo`)
- Deploys `busybox` that prints `FATAL: DB_HOST env var missing` then exits with code 1
- Waits for `CrashLoopBackOff` state (or restart_count ≥ 2)
- Posts with real `restart_count` from kubectl
- **Expected agent action:** `restart_pod`
- **Strategy selected:** `crash`

#### Scenario 5 — Repeated Failure / Escalation (`esc-demo`)
- Deploys same crashing busybox pattern as scenario 4
- Waits 35 seconds to accumulate real restarts
- Posts with real `restart_count` + hardcoded `auto_fix_attempts: 3`
- **Expected agent action:** `escalate_incident` (Slack message to `#oncall-escalation`)
- **Strategy selected:** `escalation` (triggered because `auto_fix_attempts >= 2`)

### Manual incident posting (no cluster needed)

These are the exact same payloads as `test_5_scenarios.py` — copy-pasteable curl equivalents. The backend falls back to metadata-aware simulation when the pod names don't exist in a real cluster.

```bash
# 1 — High CPU
curl -X POST http://localhost:8000/api/v1/incidents/ \
  -H "Content-Type: application/json" \
  -d '{
    "title": "High CPU detected on cpu-demo",
    "description": "CPU utilization has exceeded 90% threshold",
    "severity": "high",
    "service_name": "cpu-demo",
    "alert_source": "grafana",
    "metadata": {
      "cpu_percent": 95,
      "pod_name": "cpu-demo-6bcb98577-44jgd",
      "deployment_name": "cpu-demo",
      "namespace": "default"
    }
  }'

# 2 — Disk Full
curl -X POST http://localhost:8000/api/v1/incidents/ \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Disk Space Critical on disk-demo",
    "description": "Free space is less than 5%",
    "severity": "critical",
    "service_name": "disk-demo",
    "alert_source": "prometheus",
    "metadata": {
      "disk_percent": 97,
      "pod_name": "disk-demo-7d568c4ffb-gpwrq",
      "deployment_name": "disk-demo",
      "namespace": "default"
    }
  }'

# 3 — API Failure
curl -X POST http://localhost:8000/api/v1/incidents/ \
  -H "Content-Type: application/json" \
  -d '{
    "title": "500 Internal Server Errors Spiking on api-demo",
    "description": "High API error rate observed",
    "severity": "high",
    "service_name": "api-demo",
    "alert_source": "datadog",
    "metadata": {
      "error_rate_percent": 25,
      "http_status": 500,
      "pod_name": "api-demo-784cf84dd-27gst",
      "deployment_name": "api-demo",
      "namespace": "default",
      "fallback_service": "api-demo-fallback"
    }
  }'

# 4 — Service Down (CrashLoopBackOff)
curl -X POST http://localhost:8000/api/v1/incidents/ \
  -H "Content-Type: application/json" \
  -d '{
    "title": "CrashLoopBackOff on svc-demo",
    "description": "The service is crashing continuously",
    "severity": "critical",
    "service_name": "svc-demo",
    "alert_source": "kubernetes",
    "metadata": {
      "restart_count": 5,
      "pod_name": "svc-demo-77bdd975fb-wc4sj",
      "deployment_name": "svc-demo",
      "namespace": "default"
    }
  }'

# 5 — Repeated Failure / Escalation
curl -X POST http://localhost:8000/api/v1/incidents/ \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Repeated Failure — esc-demo",
    "description": "Auto-fix threshold exceeded",
    "severity": "critical",
    "service_name": "esc-demo",
    "alert_source": "kubernetes",
    "metadata": {
      "restart_count": 12,
      "auto_fix_attempts": 3,
      "pod_name": "esc-demo-77d4988ccb-fx4cv",
      "deployment_name": "esc-demo",
      "namespace": "default"
    }
  }'
```

> These are the exact payloads from `test_5_scenarios.py`. Run the Python script instead of copy-pasting these manually.

### Other useful curl examples

```bash
# High CPU (custom service name)
      "pod_name": "api-service-xyz",
      "namespace": "production",
      "cpu_percent": 97
    }
  }'

# Disk Full
curl -X POST http://localhost:8000/api/v1/incidents/ \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Disk Full: worker-service /var/log at 94%",
    "severity": "high",
    "service_name": "worker-service",
    "alert_source": "kubernetes",
    "metadata": {
      "pod_name": "worker-abc",
      "namespace": "production",
      "disk_percent": 94
    }
  }'

# API Failure
curl -X POST http://localhost:8000/api/v1/incidents/ \
  -H "Content-Type: application/json" \
  -d '{
    "title": "API Failure: checkout-service returning HTTP 500",
    "severity": "critical",
    "service_name": "checkout-service",
    "alert_source": "prometheus",
    "metadata": {
      "pod_name": "checkout-abc",
      "namespace": "production",
      "http_status": 500,
      "error_rate_percent": 45
    }
  }'

# Escalation (3 prior auto-fix attempts)
curl -X POST http://localhost:8000/api/v1/incidents/ \
  -H "Content-Type: application/json" \
  -d '{
    "title": "ESCALATION: auth-service unresolved after 3 auto-fix attempts",
    "severity": "critical",
    "service_name": "auth-service",
    "alert_source": "kubernetes",
    "metadata": {
      "pod_name": "auth-abc",
      "namespace": "production",
      "restart_count": 12,
      "auto_fix_attempts": 3
    }
  }'
```

**Metadata fields that drive strategy selection:**

| Field | Type | Effect |
|---|---|---|
| `pod_name` | string | Used for real K8s API calls |
| `namespace` | string | K8s namespace (default: `default`) |
| `restart_count` | int | >= 10 → escalation strategy |
| `auto_fix_attempts` | int | >= 2 → escalation strategy (highest priority) |
| `cpu_percent` | int | >= 90 → cpu_high strategy |
| `disk_percent` | int | >= 90 → disk_full strategy |
| `http_status` | int | == 500 → api_failure strategy |
| `error_rate_percent` | int | >= 20 → api_failure strategy |
| `exit_code` | int | Passed to simulation fallback |

---

## 6. AI Analysis Pipeline — How It Works

Every incident goes through this pipeline in `core_api/src/endpoints/routers/incidents.py`:

### Phase 1 — Pod Status (always runs)
```
GET /api/v1/incidents/{id}/analysis
  → run_tool("get_pod_status", {pod_name, namespace})
  → returns: phase, reason (CrashLoopBackOff/OOMKilled/etc), restart_count
```
`pod_reason` from the real K8s API drives everything. If K8s is unavailable, falls back to title/metadata simulation.

### Phase 2 — Adaptive Strategy (5 tools run in parallel)

Strategy priority order:
1. `escalation` — if `auto_fix_attempts >= 2` OR `restart_count >= 10`
2. `crash` — if pod_reason is `CrashLoopBackOff` or `Error`
3. `oom` — if pod_reason is `OOMKilled`
4. `image` — if pod_reason is `ImagePullBackOff`, `ErrImagePull`, or `InvalidImageName`
5. `cpu_high` — if `cpu_percent >= 90` (metadata)
6. `disk_full` — if `disk_percent >= 90` (metadata)
7. `api_failure` — if `http_status == 500` or `error_rate >= 20%` (metadata)
8. `perf` — fallback for everything else

### Tools per strategy

| Strategy | Tools called |
|---|---|
| `escalation` | get_pod_logs, get_pod_events, get_deployment_status, get_service_metrics, get_grafana_alerts |
| `crash` | get_pod_logs, get_pod_events, get_deployment_status, get_service_metrics, get_grafana_alerts |
| `oom` | get_service_metrics, **get_resource_limits**, **get_node_status**, get_pod_events, get_deployment_status |
| `image` | get_pod_events, get_deployment_status, get_grafana_alerts |
| `cpu_high` | get_service_metrics, **get_hpa_status**, **get_resource_limits**, get_deployment_status, get_grafana_alerts |
| `disk_full` | **get_node_status**, get_pod_logs, get_pod_events, get_deployment_status, get_grafana_alerts |
| `api_failure` | **get_service_endpoints**, get_pod_logs, get_pod_events, get_deployment_status, get_grafana_alerts |
| `perf` | get_service_metrics, get_grafana_alerts, get_deployment_status |

Bold = tools added during this session.

### All 11 MCP tools (what they actually do)

| Tool | Source | What it does |
|---|---|---|
| `get_pod_status` | K8s API | `core_v1.read_namespaced_pod()` → phase, reason, restart_count, exit_code |
| `get_pod_logs` | K8s API | `core_v1.read_namespaced_pod_log()` → last N lines, tries previous container first |
| `get_pod_events` | K8s API | `core_v1.list_namespaced_event(field_selector=involvedObject.name=pod)` |
| `get_deployment_status` | K8s API | `apps_v1.read_namespaced_deployment()` → desired/ready/available/unavailable |
| `get_service_metrics` | Prometheus | PromQL: restart count, memory usage/limits, CPU millicores, OOM killed pods |
| `get_grafana_alerts` | Prometheus | PromQL: pods in bad waiting states, pods with >10 restarts |
| `get_node_status` | K8s API | `core_v1.read_node()` → DiskPressure, MemoryPressure, PIDPressure, allocatable |
| `get_resource_limits` | K8s API | `core_v1.read_namespaced_pod()` → container resource requests/limits |
| `get_hpa_status` | K8s API | `AutoscalingV2Api().read_namespaced_horizontal_pod_autoscaler()` → current/desired replicas, CPU utilization |
| `get_service_endpoints` | K8s API | `core_v1.read_namespaced_endpoints()` → ready/not-ready endpoint IPs and pod refs |
| `restart_pod` | kubectl | `core_v1.delete_namespaced_pod()` — K8s reschedules automatically |

**Action tools (remediation):**

| Tool | Source | What it does |
|---|---|---|
| `scale_deployment` | K8s API | `apps_v1.patch_namespaced_deployment_scale()` |
| `cleanup_logs` | kubectl exec | `find /var/log -name "*.log" -mmin +60 -delete` + large files |
| `switch_to_fallback` | kubectl patch | Patches service selector to point at fallback deployment |
| `escalate_incident` | Slack API | Posts structured alert to `#oncall-escalation` channel |

**Tool source fallback chain:**
```
Real K8s API → metadata-aware simulation (if K8s unavailable)
Real Prometheus → simulated metrics (if Prometheus unreachable at host.docker.internal:9090)
```

### Phase 3 — Auto-Fix Decision

After investigation, the agent picks one action based on strategy + findings:
- `crash` + destructive allowed → `restart_pod`
- `oom` + destructive allowed → `scale_deployment` (replicas +1)
- `cpu_high` + destructive allowed → `scale_deployment` (replicas +2)
- `disk_full` + destructive allowed → `cleanup_logs`
- `api_failure` + switch_available → `switch_to_fallback`
- `escalation` → `escalate_incident` (always runs, no destructive flag needed)
- `image` → no action (human must fix image tag)

`K8S_ENABLE_DESTRUCTIVE_OPERATIONS=true` in docker-compose — destructive actions ARE enabled by default.

### Phase 4 — Gemini Analysis

All tool results are serialized into a prompt sent to `gemini-2.5-flash`. Returns:
```json
{
  "summary": "...",
  "root_cause": "...",
  "severity": "critical|high|medium|low",
  "confidence_score": 0.92,
  "strategy": "crash",
  "recommended_actions": ["...", "..."],
  "mcp_calls": [...],
  "actions_taken": [...]
}
```

### Real-time log streaming (SSE)

Frontend subscribes to `GET /api/v1/agent-logs/{incident_id}` (Server-Sent Events). The backend emits structured log entries at each phase. The AI Control page shows these live. The `log_stream_manager` in `log_streaming.py` manages the SSE buffers.

---

## 7. Key API Endpoints

```
GET    /health                                  → health check
GET    /api/v1/incidents/                       → list incidents (paginated)
POST   /api/v1/incidents/                       → create incident + trigger analysis
GET    /api/v1/incidents/{id}                   → get incident
GET    /api/v1/incidents/{id}/analysis          → get AI analysis result
POST   /api/v1/incidents/{id}/acknowledge?user= → acknowledge (requires ?user= query param)
POST   /api/v1/incidents/{id}/resolve?user=&resolution= → resolve (requires both params)
GET    /api/v1/agent/config                     → get AI agent config (mode, thresholds)
PUT    /api/v1/agent/config                     → update AI agent config
GET    /api/v1/agent/toggle                     → get AI agent enabled state
POST   /api/v1/agent/toggle?enabled=true|false  → enable/disable AI agent
GET    /api/v1/agent/status                     → agent status
GET    /api/v1/settings                         → get all settings
PUT    /api/v1/settings/ai                      → update AI settings
PUT    /api/v1/settings/alerts                  → update alert settings
PUT    /api/v1/settings/security                → update security settings
GET    /api/v1/agent-logs/{incident_id}         → SSE stream of analysis logs
GET    /api/v1/dashboard/metrics                → dashboard aggregates
GET    /metrics                                 → Prometheus metrics endpoint
```

**Important gotcha:** The acknowledge and resolve endpoints require query params, NOT a request body. FastAPI returns 422 silently if params are missing.

```bash
# Correct
curl -X POST "http://localhost:8000/api/v1/incidents/{id}/acknowledge?user=john"
curl -X POST "http://localhost:8000/api/v1/incidents/{id}/resolve?user=john&resolution=Fixed+the+config"

# Wrong (returns 422, no error message)
curl -X POST http://localhost:8000/api/v1/incidents/{id}/acknowledge
```

---

## 8. AI Agent Modes

The agent operates in 3 modes configured in the database and toggleable from the UI at `/ai-control`:

| Mode | Behaviour |
|---|---|
| `elite` | Fully autonomous — executes ALL actions without human approval |
| `plan` | Shows planned actions, waits for human approval before executing |
| `approval` | Everything requires explicit approval |

**Important:** The mode was renamed from `yolo` → `elite` during development. All backend Python code, TypeScript types, and the Gemini prompt use `elite` now. The `AIMode` enum in `schemas.py` is `ELITE = "elite"`.

---

## 9. Environment Variables Reference

All config lives in `core_api/src/settings.py` as a Pydantic `BaseSettings` class. The `load_runtime_settings()` function loads from `.env.{NODE_ENV}` → `.env.local` → `.env` in that priority order.

**Minimum required:**

```env
GEMINI_API_KEY=                    # Google AI Studio key
POSTGRES_PASSWORD=                  # Min 32 chars
```

**Full reference:**

```env
# AI
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash      # or gemini-2.0-flash, gemini-1.5-pro

# Database
POSTGRES_URL=postgresql://autoresolve:PASSWORD@postgres:5432/autoresolve

# Kubernetes
K8S_ENABLED=true
K8S_NAMESPACE=default
K8S_CONTEXT=kind-oncall-test
K8S_CONFIG_PATH=~/.kube/config
K8S_ENABLE_DESTRUCTIVE_OPERATIONS=true   # enables restart_pod, scale_deployment, cleanup_logs

# Prometheus/Grafana
PROMETHEUS_URL=http://host.docker.internal:9090
GRAFANA_ENABLED=true
GRAFANA_URL=http://grafana:3001
GRAFANA_USERNAME=admin
GRAFANA_PASSWORD=autoresolve_dev

# Slack (for escalate_incident tool)
SLACK_ENABLED=true
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/...
SLACK_BOT_TOKEN=xoxb-...
SLACK_CHANNEL=#dev-team
SLACK_CHANNEL_ID=C0XXXXXXXXX

# AI Agent
AI_AGENT_ENABLED=true

# Langfuse tracing (optional)
LANGFUSE_SECRET_KEY=
LANGFUSE_PUBLIC_KEY=
LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

---

## 10. Frontend Architecture

### API proxy (next.config.ts)
The frontend proxies all `/api/v1/*` requests to core_api. Inside Docker, `NEXT_INTERNAL_API_URL=http://core_api:8000` is used (not `localhost`). All rewrites are defined in `next.config.ts`.

### API client (web_ui/lib/api-client.ts)
Singleton `APIClient` class. All API calls go through it. It normalises endpoints to have trailing slashes (avoids 307 redirect loops from FastAPI). Errors are caught and returned as `{ status: 'error', error: { message } }` — they do NOT throw. This means `onError` in React Query mutations won't fire; you must check `response.status === 'error'` manually.

### Query keys (web_ui/lib/api-client.ts)
```typescript
queryKeys.dashboard, queryKeys.incidents(params), queryKeys.incident(id),
queryKeys.aiConfig, queryKeys.agentStatus, queryKeys.settings, ...
```
Integrations-related query keys (`integrations`, `mcpIntegrations`, `availableIntegrations`) were **removed** — the entire integrations UI was deleted.

### Key pages

| Route | File | Notes |
|---|---|---|
| `/dashboard` | `app/(dashboard)/dashboard/page.tsx` | Metrics overview |
| `/incidents` | `app/(dashboard)/incidents/page.tsx` | Incident list |
| `/incidents/[id]` | `app/(dashboard)/incidents/[id]/page.tsx` | Detail with acknowledge/resolve modals |
| `/ai-control` | `app/(dashboard)/ai-control/page.tsx` | Mode toggle, live SSE logs |
| `/settings` | `app/(dashboard)/settings/page.tsx` | AI/alert/security/API key settings |

---

## 11. What Was Removed

These things existed in the codebase at some point but were deleted. Don't try to re-add them:

- **Integrations page** (`/integrations`) — entire directory deleted. Route, components, nav link, settings tab, api-client methods, queryKeys, next.config rewrite all removed.
- **Firebase authentication** — replaced by Authentik reverse proxy
- **Anthropic Claude API** — replaced by Google Gemini
- **PagerDuty webhooks** — removed. Incidents are posted directly to `/api/v1/incidents/`
- **`/settings/integrations`** tab — removed from settings nav

---

## 12. Known Gotchas

1. **`test_5_scenarios.py` uses fake pod names on purpose.** The pod names like `cpu-demo-6bcb98577-44jgd` don't exist in any cluster. The backend silently falls back to metadata-aware simulation. This is fine — results are realistic and the full pipeline runs. To get real K8s data, either use `simulate_incidents.sh` (which creates real pods first), or replace the pod names in `test_5_scenarios.py` with actual running pods from `kubectl get pods -n default`.

2. **K8s pod names are real only if you use the shell script.** `simulate_incidents.sh` creates actual Kubernetes deployments, waits for the pod to reach the target state (e.g. `CrashLoopBackOff`), then reads the real pod name from `kubectl` before posting it to the API. This means the K8s API calls in the backend get real data.

3. **Prometheus is at `host.docker.internal:9090`.** The core_api container talks to Prometheus via the host machine. You must port-forward it: `kubectl port-forward -n monitoring svc/prometheus-kube-prometheus-prometheus 9090:9090`.

4. **`asyncio.get_event_loop()` was replaced with `asyncio.get_running_loop()`.** Python 3.10+ deprecates `get_event_loop()`. All K8s executor calls use `asyncio.get_running_loop()` now.

5. **ThreadPoolExecutor is module-level.** `_k8s_executor` is defined once at module level with `max_workers=6`. Don't create per-request executors.

6. **Trailing slashes.** FastAPI redirects requests missing trailing slashes with 307. The API client adds trailing slashes automatically. If you call the API directly with curl, add `/` at the end of list endpoints: `POST /api/v1/incidents/` not `/api/v1/incidents`.

7. **`K8S_ENABLE_DESTRUCTIVE_OPERATIONS`** must be `true` (string) in the environment. The `_run_k8s_tool` function checks `load_runtime_settings().k8s_enable_destructive_operations` before executing `restart_pod`, `scale_deployment`, `switch_to_fallback`, `cleanup_logs`.

8. **`elite` mode, not `yolo`.** The mode was renamed. Any reference to `yolo` in prompts, comments, or new code should use `elite`.

9. **Gemini model name.** Use `gemini-2.5-flash` (with the dash). The env var is `GEMINI_MODEL`.

10. **The web_ui database** (Drizzle/PostgreSQL) is separate from the core_api storage. The web_ui has its own schema for users, API keys, etc. The core_api stores incidents in its own PostgreSQL tables via SQLAlchemy.

11. **Docker mounts `~/.kube:/root/.kube:ro`** so the core_api container can use the host's kubectl config to talk to the kind cluster.

---

## 13. Docker Compose Quick Reference

```bash
# Start everything
docker compose up -d

# Stop everything
docker compose down

# Rebuild and restart one service
docker compose build core_api && docker compose up -d core_api
docker compose build web_ui && docker compose up -d web_ui

# View logs
docker compose logs -f core_api
docker compose logs -f web_ui
docker compose logs -f postgres

# Restart a service without rebuild
docker compose restart core_api

# Open a shell in a running container
docker compose exec core_api bash
docker compose exec web_ui sh

# Database access
docker compose exec postgres psql -U autoresolve autoresolve
```

---

## 14. Development Without Docker (Local)

**Backend:**
```bash
cd core_api
uv sync
cp ../.env.example .env  # edit as needed
uv run uvicorn api_server:app --reload --port 8000
```

**Frontend:**
```bash
cd web_ui
npm install
cp .env.local.example .env.local  # or create manually
npm run dev:local
```

**Frontend env vars for local dev:**
```env
NEXT_PUBLIC_API_URL=http://localhost:8000
NEXT_INTERNAL_API_URL=http://localhost:8000
DATABASE_URL=postgresql://autoresolve:autoresolve_dev@localhost:5432/autoresolve
POSTGRES_URL=postgresql://autoresolve:autoresolve_dev@localhost:5432/autoresolve
NEXT_PUBLIC_DEV_MODE=true
```

---

## 15. Incident Lifecycle (End to End)

```
POST /api/v1/incidents/
  → Incident saved to DB (status: active)
  → Background task: run_analysis(incident_id)
    → Phase 1: get_pod_status (always)
    → Phase 2: 3–5 tools in parallel (strategy-based)
    → Phase 3: auto-fix if conditions met
    → Phase 4: Gemini prompt → structured JSON
    → DB updated with analysis result (status: analyzed)
  → SSE stream /api/v1/agent-logs/{id} emits events throughout

UI polling:
  → GET /api/v1/incidents/{id}/analysis every 3s until status=analyzed
  → Frontend renders investigation timeline from mcp_calls array
  → Each call shows: tool name, duration_ms, source (K8s API/Prometheus/simulated/action)
```

---

## 16. Adding a New MCP Tool

To add a new investigation or action tool, you need to touch **3 files**:

### 1. `core_api/src/endpoints/routers/incidents.py`

Add real implementation in `_run_k8s_tool()` (for K8s tools) or `_run_grafana_tool()` (for Prometheus tools) or `_run_action_tool()` (for remediation actions).

Add simulation fallback in `_simulate_k8s_tool()`.

Add the tool call to the relevant strategy's `phase2_coros` list.

Add `_pick("your_tool_name")` after the gather call if you want the result available as a named variable.

### 2. `web_ui/components/incidents/incident-ai-analysis.tsx`

Add an entry to the `TOOL_META` object:
```typescript
your_tool_name: {
  icon: SomeIcon,
  label: 'Human Readable Name',
  color: 'text-blue-600',
  bg: 'bg-blue-50',
  source: 'k8s' | 'prometheus' | 'action',
  command: 'kubectl ... {pod} -n {ns}'
}
```

Import any new Lucide icon at the top.

### 3. That's it — the timeline renders automatically.

The investigation timeline UI (`incident-ai-analysis.tsx`) reads `mcp_calls` from the API response. Any tool that appears in `mcp_calls` gets rendered using `TOOL_META`. If the tool isn't in `TOOL_META`, it renders with a generic fallback icon.
