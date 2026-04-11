# 19. MCP Architecture — How AI Talks to Infrastructure

[← Back to Index](../README.md) | [Prev: Roadmap](../18-roadmap/README.md)

---

## Table of Contents

1. [What is MCP and Why We Need It](#1-what-is-mcp-and-why-we-need-it)
2. [MCP in Our System — The Big Picture](#2-mcp-in-our-system--the-big-picture)
3. [How MCP Servers Are Spawned & Connected](#3-how-mcp-servers-are-spawned--connected)
4. [MCP Communication Protocol (STDIO / JSON-RPC)](#4-mcp-communication-protocol-stdio--json-rpc)
5. [All MCP Servers & Their Tools](#5-all-mcp-servers--their-tools)
6. [Full Execution Flow: Alert → MCP → kubectl → Resolution](#6-full-execution-flow-alert--mcp--kubectl--resolution)
7. [How MCP Runs Commands on the Server](#7-how-mcp-runs-commands-on-the-server)
8. [Agno Framework — The Agent-MCP Bridge](#8-agno-framework--the-agent-mcp-bridge)
9. [ObservaAI MCP Server (IDE Integration)](#9-observaai-mcp-server-ide-integration)
10. [Security, Auth & Safety Mechanisms](#10-security-auth--safety-mechanisms)
11. [What Happens When MCP is Unavailable](#11-what-happens-when-mcp-is-unavailable)
12. [Adding a New MCP Integration](#12-adding-a-new-mcp-integration)

---

## 1. What is MCP and Why We Need It

### The Problem Without MCP

Without MCP, an AI agent analyzing an incident would work like this:

```
Human: "Pod checkout-api is crashing"
AI:    "I think it might be an OOM kill. Can you run kubectl logs
        checkout-api and paste the output?"
Human: *runs command, copies 200 lines of logs*
AI:    "Looks like exit code 137. Can you also check kubectl describe pod?"
Human: *runs another command, pastes output*
AI:    "OK, it's OOM. Can you increase memory limits?"
Human: *manually edits yaml, applies it*
```

This is slow, manual, and defeats the purpose of automation.

### The Solution With MCP

**MCP (Model Context Protocol)** is an open standard that lets AI models directly call tools on real infrastructure — no human copy-pasting needed.

```
Alert: "Pod checkout-api is crashing"
AI Agent:
  → calls kubernetes.pods_log("checkout-api")      [MCP tool call]
  → calls kubernetes.pods_get("checkout-api")       [MCP tool call]
  → calls grafana.query("memory_usage_5m")          [MCP tool call]
  → analyzes all context in one shot
  → calls kubernetes.pods_delete("checkout-api")    [MCP tool call - remediation]
  → RESOLVED in 45 seconds, zero human intervention
```

**MCP gives our AI agents hands.** Instead of just thinking about what to do, the AI can actually *do it*.

---

## 2. MCP in Our System — The Big Picture

Our platform uses MCP in **two distinct roles**:

### Role 1: ObservaAI — MCP Server (provides tools to IDEs)

ObservaAI **acts as an MCP server** that exposes tools to IDEs like Cursor:

```
┌──────────────────────────────────────────────────────────────┐
│  IDE (Cursor / VS Code)                                      │
│                                                              │
│  User asks: "What observability gaps does this PR have?"     │
│                                                              │
│  IDE sends JSON-RPC request via stdin ───────────────────┐   │
└──────────────────────────────────────────────────────────┼───┘
                                                           │
                                                           ▼
┌──────────────────────────────────────────────────────────────┐
│  ObservaAI MCP Server (mcp/server.go)                        │
│                                                              │
│  Registered Tools:                                           │
│  ├── search_repo(query) → Search codebase for patterns      │
│  └── get_pr_details(pr_number) → Fetch PR diff & metadata   │
│                                                              │
│  Protocol: JSON-RPC 2.0 over stdin/stdout                    │
│  Transport: STDIO (standard input/output streams)            │
└──────────────────────────────────────────────────────────────┘
         │                              │
         ▼                              ▼
┌─────────────────┐           ┌─────────────────┐
│  GitHub API     │           │  Local Codebase  │
│  (go-github)    │           │  (file search)   │
└─────────────────┘           └─────────────────┘
```

### Role 2: AutoResolve — MCP Client (consumes tools from MCP servers)

AutoResolve **spawns and calls MCP servers** to let the AI agent interact with infrastructure:

```
┌──────────────────────────────────────────────────────────────┐
│  AutoResolve Backend (FastAPI / Python)                       │
│                                                              │
│  ┌────────────────────────────────────────────────────────┐  │
│  │  AI Agent (Claude via Agno Framework)                  │  │
│  │                                                        │  │
│  │  "I need to check pod logs and Grafana metrics"        │  │
│  │                                                        │  │
│  │  Tool calls:                                           │  │
│  │  ├── kubernetes.pods_log("checkout-api-7b9f")          │  │
│  │  ├── kubernetes.events_list("prod")                    │  │
│  │  ├── grafana.query_metrics("cpu_usage_5m")             │  │
│  │  └── github.get_pr_details("owner/repo", 42)          │  │
│  └──────┬──────────────┬──────────────┬───────────────────┘  │
│         │              │              │                       │
│         ▼              ▼              ▼                       │
│  ┌────────────┐ ┌────────────┐ ┌────────────┐               │
│  │ Kubernetes │ │  Grafana   │ │  GitHub    │               │
│  │ MCP Server │ │ MCP Server │ │ MCP Server │               │
│  │ (subprocess│ │ (subprocess│ │ (subprocess│               │
│  │  via npx)  │ │  via npx)  │ │  via npx)  │               │
│  └─────┬──────┘ └─────┬──────┘ └─────┬──────┘               │
└────────┼───────────────┼──────────────┼──────────────────────┘
         │               │              │
         ▼               ▼              ▼
┌─────────────┐  ┌─────────────┐  ┌──────────────┐
│ Kubernetes  │  │  Grafana    │  │  GitHub      │
│ API Server  │  │  HTTP API   │  │  REST API    │
│ (kubectl)   │  │  (metrics)  │  │  (PRs/repos) │
└─────────────┘  └─────────────┘  └──────────────┘
```

---

## 3. How MCP Servers Are Spawned & Connected

### Spawning Mechanism

MCP servers are **spawned as child processes** by the AutoResolve backend. Each MCP server runs as an independent process communicating over STDIO:

```python
# How an MCP server is spawned (simplified)
import subprocess

# Kubernetes MCP Server — spawned via npx
k8s_mcp_process = subprocess.Popen(
    ["npx", "-y", "kubernetes-mcp-server@latest"],
    stdin=subprocess.PIPE,     # We write JSON-RPC requests here
    stdout=subprocess.PIPE,    # We read JSON-RPC responses here
    stderr=subprocess.PIPE,    # Error output
    env={
        "KUBECONFIG": "/root/.kube/config",
        "NAMESPACE": "production"
    }
)
```

### Lifecycle Management

```
Application Startup (FastAPI lifespan)
    │
    ├── 1. Initialize PostgreSQL connection pool
    ├── 2. Initialize agent settings
    ├── 3. Start MCP servers (if configured):
    │       ├── Spawn kubernetes-mcp-server (npx subprocess)
    │       ├── Spawn github-mcp-server (npx subprocess)
    │       └── Spawn grafana-mcp-server (npx subprocess)
    ├── 4. Verify MCP health (tools/list call)
    └── 5. Register tools with Agno agent
    │
    │   ... application running, handling incidents ...
    │
Application Shutdown
    │
    ├── 1. Stop MCP server processes
    ├── 2. Close database connections
    └── 3. Cleanup resources
```

### Connection Architecture

```
┌─────────────────────────────────────────────────────────┐
│            AutoResolve Backend Process                    │
│                                                         │
│  ┌──────────────────────────────────┐                   │
│  │  Agno Agent (Python)             │                   │
│  │  - Holds conversation with Claude │                  │
│  │  - Manages tool calls            │                   │
│  └──────────┬───────────────────────┘                   │
│             │ (function call)                            │
│  ┌──────────▼───────────────────────┐                   │
│  │  MCP Client Layer (mcp.py)       │                   │
│  │  - JSON-RPC message formatting   │                   │
│  │  - Request/response correlation  │                   │
│  │  - Timeout handling              │                   │
│  └──┬──────────┬──────────┬─────────┘                   │
│     │          │          │                              │
│     │ STDIO    │ STDIO    │ STDIO                       │
│     │(pipe)    │(pipe)    │(pipe)                       │
│     ▼          ▼          ▼                              │
│  ┌──────┐  ┌──────┐  ┌──────┐                          │
│  │K8s   │  │Grafana│  │GitHub│   ← Child processes      │
│  │MCP   │  │MCP   │  │MCP   │     spawned by backend    │
│  │Server│  │Server│  │Server│                            │
│  └──┬───┘  └──┬───┘  └──┬───┘                          │
└─────┼─────────┼─────────┼───────────────────────────────┘
      │         │         │
      │ HTTPS   │ HTTP    │ HTTPS
      ▼         ▼         ▼
┌──────────┐ ┌────────┐ ┌────────┐
│K8s API   │ │Grafana │ │GitHub  │   ← External services
│Server    │ │Server  │ │API     │
└──────────┘ └────────┘ └────────┘
```

---

## 4. MCP Communication Protocol (STDIO / JSON-RPC)

### Transport Layer: STDIO

MCP servers communicate over **standard input/output streams** (STDIO). The parent process (our backend) writes JSON to the server's `stdin` and reads responses from `stdout`.

```
┌────────────────┐      stdin (pipe)      ┌────────────────┐
│                │ ──────────────────────▶ │                │
│  AutoResolve   │                        │  MCP Server    │
│  Backend       │ ◀────────────────────── │  (subprocess)  │
│                │      stdout (pipe)      │                │
└────────────────┘                        └────────────────┘
```

**Why STDIO?**
- No network ports needed (no firewall issues)
- Process isolation (each MCP server is independent)
- Simple lifecycle (kill process = stop server)
- Standard across all MCP server implementations

### Message Format: JSON-RPC 2.0

Every message follows the JSON-RPC 2.0 specification:

**Request (Backend → MCP Server):**
```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "tools/call",
  "params": {
    "name": "pods_log",
    "arguments": {
      "name": "checkout-api-7b9f",
      "namespace": "production",
      "tail": 100
    }
  }
}
```

**Response (MCP Server → Backend):**
```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "result": {
    "content": [
      {
        "type": "text",
        "text": "2024-01-15T10:22:55Z ERROR OutOfMemoryError: Java heap space\n2024-01-15T10:22:55Z ERROR   at com.checkout.OrderProcessor.process(OrderProcessor.java:142)\n..."
      }
    ]
  }
}
```

### Key JSON-RPC Methods

| Method | Direction | Purpose |
|--------|-----------|---------|
| `initialize` | Client → Server | Handshake, negotiate capabilities |
| `tools/list` | Client → Server | Discover available tools |
| `tools/call` | Client → Server | Execute a specific tool |
| `resources/list` | Client → Server | List available resources |
| `resources/read` | Client → Server | Read a specific resource |
| `notifications/initialized` | Client → Server | Confirm initialization complete |

### Full Handshake Sequence

```
Backend                              MCP Server
   │                                      │
   │──── initialize ─────────────────────▶│
   │     {protocol: "2024-11-05",         │
   │      capabilities: {tools: true}}    │
   │                                      │
   │◀──── initialize response ────────────│
   │      {protocol: "2024-11-05",        │
   │       serverInfo: {name: "k8s-mcp"}, │
   │       capabilities: {tools: true}}   │
   │                                      │
   │──── notifications/initialized ──────▶│
   │                                      │
   │──── tools/list ─────────────────────▶│
   │                                      │
   │◀──── tools list response ────────────│
   │      {tools: [                       │
   │        {name: "pods_list", ...},     │
   │        {name: "pods_get", ...},      │
   │        {name: "pods_log", ...}       │
   │      ]}                              │
   │                                      │
   │  ... ready for tool calls ...        │
   │                                      │
   │──── tools/call ─────────────────────▶│
   │     {name: "pods_log",               │
   │      arguments: {name: "checkout"}}  │
   │                                      │
   │◀──── tool result ───────────────────│
   │      {content: [{type: "text",       │
   │       text: "ERROR OOM..."}]}        │
```

---

## 5. All MCP Servers & Their Tools

### 5.1 Kubernetes MCP Server

**Package:** `kubernetes-mcp-server` (npm)
**Spawn command:** `npx -y kubernetes-mcp-server@latest`
**Auth:** Reads `~/.kube/config` or in-cluster service account

```
┌──────────────────────────────────────────────────────────────┐
│  Kubernetes MCP Server                                        │
│                                                              │
│  ┌──────────────────────────────────────────────────────┐    │
│  │  Tools                                                │    │
│  │                                                      │    │
│  │  pods_list(namespace)                                │    │
│  │    → kubectl get pods -n <namespace> -o json         │    │
│  │    → Returns: [{name, status, restarts, age}, ...]   │    │
│  │                                                      │    │
│  │  pods_get(name, namespace)                           │    │
│  │    → kubectl describe pod <name> -n <namespace>      │    │
│  │    → Returns: full pod spec, status, conditions      │    │
│  │                                                      │    │
│  │  pods_log(name, namespace, tail)                     │    │
│  │    → kubectl logs <name> -n <namespace> --tail=<N>   │    │
│  │    → Returns: log text (last N lines)                │    │
│  │                                                      │    │
│  │  pods_delete(name, namespace)                        │    │
│  │    → kubectl delete pod <name> -n <namespace>        │    │
│  │    → Returns: confirmation + new pod status          │    │
│  │    ⚠ DESTRUCTIVE — requires safety gate              │    │
│  │                                                      │    │
│  │  deployments_get(name, namespace)                    │    │
│  │    → kubectl get deployment <name> -n <namespace>    │    │
│  │    → Returns: replicas, strategy, conditions         │    │
│  │                                                      │    │
│  │  deployments_scale(name, namespace, replicas)        │    │
│  │    → kubectl scale deployment <name> --replicas=<N>  │    │
│  │    → Returns: scaling confirmation                   │    │
│  │    ⚠ DESTRUCTIVE if scaling down                     │    │
│  │                                                      │    │
│  │  events_list(namespace)                              │    │
│  │    → kubectl get events -n <namespace> --sort-by=.   │    │
│  │    → Returns: [{type, reason, message, time}, ...]   │    │
│  │                                                      │    │
│  │  resources_get(name, namespace)                      │    │
│  │    → kubectl top pod <name> -n <namespace>           │    │
│  │    → Returns: CPU/memory usage                       │    │
│  └──────────────────────────────────────────────────────┘    │
│                                                              │
│  Auth: KUBECONFIG env var → ~/.kube/config                   │
│  Protocol: STDIO (stdin/stdout JSON-RPC)                     │
└──────────────────────────────────────────────────────────────┘
                         │
                         │  HTTPS (port 6443)
                         ▼
              ┌─────────────────────┐
              │  Kubernetes API     │
              │  Server (cluster)   │
              │                     │
              │  ┌───────────────┐  │
              │  │ etcd (state)  │  │
              │  └───────────────┘  │
              │  ┌───────────────┐  │
              │  │ kubelet       │  │
              │  │ (node agent)  │  │
              │  └───────────────┘  │
              └─────────────────────┘
```

### 5.2 GitHub MCP Server

**Package:** `github-mcp-server` (npm)
**Spawn command:** `npx -y @modelcontextprotocol/server-github`
**Auth:** `GITHUB_TOKEN` environment variable

```
┌──────────────────────────────────────────────────────────────┐
│  GitHub MCP Server                                            │
│                                                              │
│  Tools:                                                      │
│  ├── search_repos(query)                                    │
│  │     → Search repositories by keyword                      │
│  │     → Used to find: recent deployments, related services  │
│  │                                                          │
│  ├── get_pr_details(owner, repo, pr_number)                 │
│  │     → Fetch PR diff, files changed, commit messages       │
│  │     → Used to: correlate incidents with recent changes    │
│  │                                                          │
│  ├── create_issue(owner, repo, title, body)                 │
│  │     → Create incident tracking issue                      │
│  │     → Used to: auto-create post-incident tickets          │
│  │                                                          │
│  └── list_commits(owner, repo, since)                       │
│        → List recent commits                                 │
│        → Used to: identify what changed before incident      │
│                                                              │
│  Auth: GITHUB_TOKEN env var                                  │
│  Protocol: STDIO (stdin/stdout JSON-RPC)                     │
└──────────────────────────────────────────────────────────────┘
                         │
                         │  HTTPS
                         ▼
              ┌─────────────────────┐
              │  GitHub REST API    │
              │  api.github.com     │
              └─────────────────────┘
```

### 5.3 Grafana MCP Server

**Package:** `grafana-mcp-server` (npm)
**Spawn command:** `npx -y @modelcontextprotocol/server-grafana`
**Auth:** `GRAFANA_API_KEY` + `GRAFANA_URL` environment variables

```
┌──────────────────────────────────────────────────────────────┐
│  Grafana MCP Server                                           │
│                                                              │
│  Tools:                                                      │
│  ├── query_metrics(query, datasource, timerange)            │
│  │     → Execute PromQL/InfluxQL/LogQL queries               │
│  │     → Used to: get CPU/memory/error trends                │
│  │     → Example: rate(http_errors_total[5m])                │
│  │                                                          │
│  ├── list_dashboards()                                      │
│  │     → List all Grafana dashboards                         │
│  │     → Used to: find relevant monitoring panels            │
│  │                                                          │
│  └── get_dashboard(uid)                                     │
│        → Get dashboard JSON definition                       │
│        → Used to: understand what's being monitored          │
│                                                              │
│  Auth: GRAFANA_API_KEY env var                               │
│  Protocol: STDIO (stdin/stdout JSON-RPC)                     │
└──────────────────────────────────────────────────────────────┘
                         │
                         │  HTTP/HTTPS
                         ▼
              ┌─────────────────────┐
              │  Grafana Server     │
              │  (+ Prometheus      │
              │   data source)      │
              └─────────────────────┘
```

### 5.4 Notion Direct API (Non-MCP)

```
┌──────────────────────────────────────────────────────────────┐
│  Notion Direct Integration (notion_direct.py)                │
│                                                              │
│  NOT an MCP server — uses Notion HTTP API directly           │
│                                                              │
│  Methods:                                                    │
│  ├── create_page(database_id, properties)                   │
│  │     → Create incident documentation page                  │
│  │                                                          │
│  └── update_database(page_id, properties)                   │
│        → Update incident status/notes                        │
│                                                              │
│  Auth: NOTION_API_KEY env var                                │
│  Protocol: Direct HTTP (httpx client)                        │
└──────────────────────────────────────────────────────────────┘
                         │
                         │  HTTPS
                         ▼
              ┌─────────────────────┐
              │  Notion API         │
              │  api.notion.com     │
              └─────────────────────┘
```

---

## 6. Full Execution Flow: Alert → MCP → kubectl → Resolution

### Complete Walkthrough: "Pod CrashLoopBackOff" Incident

```
TIME   EVENT
─────  ──────────────────────────────────────────────────────────

t+0s   PagerDuty detects: Pod checkout-api health check failing
       │
       ▼
t+1s   Webhook arrives at AutoResolve
       POST /webhook/pagerduty
       │
       ├── HMAC-SHA256 signature verified ✓
       ├── V3 payload parsed:
       │   {
       │     "title": "Pod checkout-api-7b9f CrashLoopBackOff",
       │     "severity": "critical",
       │     "service": "checkout"
       │   }
       ├── Incident created in PostgreSQL (status: OPEN)
       └── Background task triggered: OncallAgentTrigger
       │
       ▼
t+2s   Alert Classification
       │
       ├── Pattern match: "CrashLoopBackOff" → alert_type = "pod_crash"
       ├── Check deterministic resolver:
       │   pod_crash → restart pod (confidence: medium)
       │   → Confidence not "high" enough → proceed to AI analysis
       └── Trigger AI Agent with MCP
       │
       ▼
t+3s   MCP Context Fetching (parallel calls)
       │
       ├── [MCP Call 1] kubernetes.pods_get("checkout-api-7b9f", "prod")
       │   │
       │   │  Backend → stdin → K8s MCP Server:
       │   │  {"jsonrpc":"2.0","id":1,"method":"tools/call",
       │   │   "params":{"name":"pods_get","arguments":
       │   │   {"name":"checkout-api-7b9f","namespace":"prod"}}}
       │   │
       │   │  K8s MCP Server → kubectl get pod checkout-api-7b9f -n prod -o json
       │   │  K8s API Server → responds with pod spec
       │   │
       │   │  K8s MCP Server → stdout → Backend:
       │   │  {"jsonrpc":"2.0","id":1,"result":{"content":[{"type":"text",
       │   │   "text":"{status: CrashLoopBackOff, restarts: 15,
       │   │    exitCode: 137, reason: OOMKilled}"}]}}
       │   │
       │   └── Result: Pod is OOM-killed, exit code 137, 15 restarts
       │
       ├── [MCP Call 2] kubernetes.pods_log("checkout-api-7b9f", "prod", 50)
       │   │
       │   │  K8s MCP → kubectl logs checkout-api-7b9f -n prod --tail=50
       │   │
       │   └── Result: "java.lang.OutOfMemoryError: Java heap space
       │                 at com.checkout.OrderProcessor.process:142"
       │
       ├── [MCP Call 3] kubernetes.events_list("prod")
       │   │
       │   │  K8s MCP → kubectl get events -n prod --sort-by='.lastTimestamp'
       │   │
       │   └── Result: "OOMKilled container checkout in pod checkout-api-7b9f
       │                 Memory limit: 512Mi, Usage: 512Mi"
       │
       ├── [MCP Call 4] grafana.query_metrics("container_memory_usage", "1h")
       │   │
       │   │  Grafana MCP → Grafana API → Prometheus query
       │   │
       │   └── Result: Memory trending upward: 300Mi → 450Mi → 512Mi (limit)
       │                Spike started 25 min ago
       │
       └── [MCP Call 5] github.list_commits("owner/checkout-api", since="2h")
           │
           │  GitHub MCP → GitHub API
           │
           └── Result: Commit abc123 "Add bulk order processing" merged 30min ago
       │
       ▼
t+8s   AI Analysis (Claude API call with all MCP context)
       │
       │  System Prompt:
       │  "You are an SRE agent. Analyze this incident using the
       │   infrastructure context provided. Return structured JSON
       │   with root_cause, confidence, and remediation actions."
       │
       │  Context provided to Claude:
       │  - Pod status: CrashLoopBackOff, OOMKilled, 15 restarts
       │  - Logs: OutOfMemoryError at OrderProcessor.java:142
       │  - Events: Memory limit 512Mi exhausted
       │  - Metrics: Memory trending up over 25 min
       │  - Git: Bulk order processing commit 30min ago
       │
       │  Claude Response:
       │  {
       │    "summary": "OOM kill caused by memory leak in new bulk
       │                order processing feature (commit abc123)",
       │    "root_cause": "OrderProcessor.process() loads all orders
       │                   into memory without pagination. Bulk orders
       │                   exceed 512Mi heap limit.",
       │    "confidence": 92,
       │    "impact": "Checkout service down for all users",
       │    "actions": [
       │      {
       │        "type": "restart_pod",
       │        "target": "checkout-api-7b9f",
       │        "tool": "kubernetes.pods_delete",
       │        "reason": "Reset heap, restore service immediately",
       │        "destructive": false,
       │        "priority": 1
       │      },
       │      {
       │        "type": "increase_memory",
       │        "target": "checkout-api deployment",
       │        "tool": "kubernetes.resources_patch",
       │        "params": {"memory_limit": "1Gi"},
       │        "reason": "Buy time while code fix is deployed",
       │        "destructive": true,
       │        "priority": 2
       │      },
       │      {
       │        "type": "notify",
       │        "channel": "slack",
       │        "message": "OOM in checkout-api due to commit abc123",
       │        "priority": 3
       │      }
       │    ]
       │  }
       │
       ▼
t+10s  Decision Gate (based on AI mode setting)
       │
       ├── If PLAN mode:
       │   └── Store analysis → Display on dashboard → DONE (no execution)
       │
       ├── If APPROVAL mode:
       │   ├── Store analysis as "pending_approval"
       │   ├── Send SSE event to frontend dashboard
       │   ├── User sees: [APPROVE] [REJECT] buttons per action
       │   └── Wait for human decision...
       │
       └── If YOLO mode (confidence 92% >= threshold 70%):
           └── Auto-execute all actions ↓
       │
       ▼
t+11s  Action Execution via MCP
       │
       ├── Action 1: Restart Pod
       │   │
       │   │  Backend → K8s MCP Server (via stdin):
       │   │  {"method":"tools/call","params":{"name":"pods_delete",
       │   │   "arguments":{"name":"checkout-api-7b9f","namespace":"prod"}}}
       │   │
       │   │  K8s MCP Server internally:
       │   │  → kubectl delete pod checkout-api-7b9f -n prod
       │   │  → K8s API Server processes deletion
       │   │  → ReplicaSet creates new pod automatically
       │   │
       │   │  Response: {"result": "pod deleted, new pod starting"}
       │   │
       │   └── Action logged: {status: "executed", result: "success"}
       │
       ├── Action 2: Notify team
       │   │
       │   │  SlackNotifier.send():
       │   │  POST https://hooks.slack.com/services/...
       │   │  "🔴 INCIDENT: OOM in checkout-api
       │   │   Root cause: Memory leak in bulk order feature (abc123)
       │   │   Action taken: Pod restarted, monitoring recovery"
       │   │
       │   └── Action logged: {status: "executed", result: "sent"}
       │
       ▼
t+15s  Post-Action Verification via MCP
       │
       ├── [MCP Call] kubernetes.pods_get("checkout-api-*", "prod")
       │   → New pod running, status: Running, restarts: 0
       │
       ├── [MCP Call] grafana.query_metrics("http_error_rate", "5m")
       │   → Error rate dropping: 100% → 5% → 0%
       │
       └── Verification: Service recovered ✓
       │
       ▼
t+16s  Resolution
       │
       ├── Incident status → RESOLVED
       ├── PagerDuty: Acknowledge + Resolve via API
       ├── Timeline recorded in PostgreSQL
       ├── Dashboard updated via SSE
       └── Report generated (JSON + Markdown)
       │
       ▼
       TOTAL TIME: 16 seconds (vs. 45+ minutes manually)
```

---

## 7. How MCP Runs Commands on the Server

This is the critical question: **How does an AI model actually execute kubectl commands on a real cluster?**

### The Chain of Trust

```
Claude AI (cloud)
    │
    │  API call with tool_use
    │  "I want to call kubernetes.pods_delete"
    │
    ▼
AutoResolve Backend (our server)
    │
    │  Receives tool call from Claude API response
    │  Validates: Is this action allowed? (safety gates)
    │  Formats JSON-RPC message
    │
    ▼
MCP Client Layer (mcp.py)
    │
    │  Writes JSON-RPC to subprocess stdin
    │  {"method":"tools/call","params":{"name":"pods_delete",...}}
    │
    ▼
Kubernetes MCP Server (child process on our server)
    │
    │  Parses JSON-RPC request
    │  Translates to Kubernetes API call
    │  Uses kubeconfig for authentication
    │
    ▼
Kubernetes API Server (cluster)
    │
    │  Authenticates via kubeconfig/service account
    │  Authorizes via RBAC
    │  Executes the operation
    │
    ▼
kubelet (node)
    │
    │  Kills the pod container
    │  ReplicaSet creates replacement
    │
    ▼
Result flows back up the chain
```

### Key Points

1. **Claude AI never touches the server directly.** It returns a structured tool call in its API response. Our backend code decides whether to execute it.

2. **The MCP server runs on OUR server**, not in the cloud. It has local access to kubeconfig, environment variables, and network connectivity to the cluster.

3. **Every action passes through our safety layer** before reaching the MCP server. The AI proposes; we decide.

4. **The Kubernetes MCP server uses the standard Kubernetes client library** internally. It's essentially a kubectl wrapper that speaks JSON-RPC.

### Three Implementation Layers (Fallback Chain)

```python
# Layer 1: Agno + MCP (preferred — full AI agent with tools)
class KubernetesAgnoMCPIntegration(MCPIntegration):
    """Uses Agno framework to run MCP server as subprocess.
       AI agent can call tools directly during analysis."""

    async def connect(self):
        self.server = await spawn_mcp_server(
            "npx", "-y", "kubernetes-mcp-server@latest"
        )

    async def execute_action(self, action, params):
        return await self.server.call_tool(action, params)


# Layer 2: Direct STDIO MCP (simpler — raw JSON-RPC)
class KubernetesMCPStdio(MCPIntegration):
    """Directly manages MCP server subprocess and JSON-RPC messages.
       No Agno framework — manual protocol handling."""

    async def connect(self):
        self.process = subprocess.Popen(
            ["npx", "-y", "kubernetes-mcp-server@latest"],
            stdin=PIPE, stdout=PIPE
        )

    async def call_tool(self, name, args):
        request = json.dumps({"jsonrpc":"2.0","method":"tools/call",...})
        self.process.stdin.write(request)
        return json.loads(self.process.stdout.readline())


# Layer 3: Direct kubectl (fallback — no MCP server at all)
class KubernetesDirectIntegration(MCPIntegration):
    """Runs kubectl commands directly as subprocesses.
       Used when MCP servers fail to start."""

    async def execute_action(self, action, params):
        if action == "pods_delete":
            result = subprocess.run(
                ["kubectl", "delete", "pod", params["name"],
                 "-n", params["namespace"]],
                capture_output=True
            )
            return result.stdout.decode()
```

---

## 8. Agno Framework — The Agent-MCP Bridge

### What Agno Does

Agno is the **glue between Claude AI and MCP servers**. It handles the complex orchestration:

```
┌─────────────────────────────────────────────────────────────────┐
│  Agno Agent                                                      │
│                                                                  │
│  1. Registers MCP tools as Claude function definitions           │
│  2. Sends messages to Claude API                                 │
│  3. When Claude returns a tool_use, Agno:                        │
│     a. Routes the call to the correct MCP server                 │
│     b. Sends JSON-RPC via STDIO                                  │
│     c. Reads the response                                        │
│     d. Feeds result back to Claude for next reasoning step       │
│  4. Manages multi-turn conversation (AI may call 5+ tools)       │
│  5. Streams intermediate results via SSE to frontend             │
└─────────────────────────────────────────────────────────────────┘
```

### How Agno Registers MCP Tools with Claude

```python
from agno.agent import Agent
from agno.models.anthropic import Claude
from agno.tools.mcp import MCPTools

# 1. Create MCP tool connection
k8s_mcp = MCPTools(
    command="npx",
    args=["-y", "kubernetes-mcp-server@latest"],
    env={"KUBECONFIG": "/root/.kube/config"}
)

# 2. Create agent with MCP tools
agent = Agent(
    model=Claude(id="claude-sonnet-4-5-20250929"),
    tools=[k8s_mcp],                    # MCP tools auto-registered
    instructions=[
        "You are an SRE agent.",
        "Analyze incidents and recommend actions.",
        "Use kubernetes tools to fetch live context.",
        "Return structured JSON with confidence scores."
    ]
)

# 3. Run the agent — Agno handles the tool-call loop
response = await agent.arun(
    message="Pod checkout-api-7b9f is in CrashLoopBackOff. "
            "Fetch logs, events, and metrics. Diagnose and fix.",
    stream=True  # SSE streaming to frontend
)
```

### Multi-Turn Tool Call Loop

```
Agno Agent
    │
    │── Send to Claude: "Diagnose pod crash"
    │
    │◀─ Claude responds: tool_use("kubernetes.pods_get", {...})
    │
    │── Route to K8s MCP Server → get pod status
    │── Feed result back to Claude
    │
    │◀─ Claude responds: tool_use("kubernetes.pods_log", {...})
    │
    │── Route to K8s MCP Server → get pod logs
    │── Feed result back to Claude
    │
    │◀─ Claude responds: tool_use("grafana.query_metrics", {...})
    │
    │── Route to Grafana MCP Server → get CPU metrics
    │── Feed result back to Claude
    │
    │◀─ Claude responds: FINAL ANALYSIS (no more tool calls)
    │   {root_cause: "OOM kill", confidence: 92, actions: [...]}
    │
    └── Return structured result
```

---

## 9. ObservaAI MCP Server (IDE Integration)

ObservaAI runs its **own MCP server** that IDEs can connect to:

### How It Works

```
┌──────────────────────────────────────────────────────────────┐
│                                                              │
│   Cursor IDE                                                 │
│                                                              │
│   1. User configures MCP server in Cursor settings:          │
│      {                                                       │
│        "mcpServers": {                                       │
│          "observaai": {                                      │
│            "command": "./observaai",                          │
│            "args": ["chat", "--mcp-mode"]                    │
│          }                                                   │
│        }                                                     │
│      }                                                       │
│                                                              │
│   2. Cursor spawns: ./observaai chat --mcp-mode              │
│      (communicates via stdin/stdout)                         │
│                                                              │
│   3. Cursor calls tools/list → gets available tools          │
│                                                              │
│   4. User asks: "What observability does this PR need?"      │
│      Cursor calls: tools/call("get_pr_details", {pr: 42})   │
│                                                              │
│   5. ObservaAI MCP server:                                   │
│      a. Fetches PR diff from GitHub API                      │
│      b. Sends diff to Claude for observability analysis      │
│      c. Returns suggestions to Cursor                        │
│                                                              │
│   6. User sees inline suggestions in their IDE               │
│                                                              │
└──────────────────────────────────────────────────────────────┘
```

### MCP Server Implementation (Go)

```go
// mcp/server.go — JSON-RPC server over stdin/stdout

func StartMCPServer() {
    scanner := bufio.NewScanner(os.Stdin)
    encoder := json.NewEncoder(os.Stdout)

    for scanner.Scan() {
        var request MCPRequest
        json.Unmarshal(scanner.Bytes(), &request)

        switch request.Method {
        case "mcp.manifest":
            // Return available tools
            encoder.Encode(MCPResponse{
                Result: MCPManifest{
                    Tools: []MCPTool{
                        {
                            Name:        "search_repo",
                            Description: "Search repository code",
                            Parameters:  []MCPParam{{Name: "query", Type: "string"}},
                        },
                        {
                            Name:        "get_pr_details",
                            Description: "Get PR diff and metadata",
                            Parameters:  []MCPParam{{Name: "pr_number", Type: "integer"}},
                        },
                    },
                },
            })

        case "tools/call":
            // Execute the requested tool
            switch request.Params.Name {
            case "search_repo":
                result := searchRepository(request.Params.Arguments["query"])
                encoder.Encode(MCPResponse{Result: result})

            case "get_pr_details":
                prNum := request.Params.Arguments["pr_number"]
                details := github.FetchPRDetails(prNum)
                encoder.Encode(MCPResponse{Result: details})
            }
        }
    }
}
```

### How This Connects to the Larger System

```
┌────────────────────────────────────────────────────────────┐
│                    Developer Workflow                        │
│                                                            │
│  ┌──────────┐    ┌──────────┐    ┌──────────────────────┐  │
│  │  Write   │───▶│  Open    │───▶│  ObservaAI MCP in   │  │
│  │  Code    │    │  PR      │    │  Cursor suggests:    │  │
│  │          │    │          │    │  "Add logging here"  │  │
│  └──────────┘    └──────────┘    │  "Missing metrics"   │  │
│                                  └──────────┬───────────┘  │
│                                             │              │
│                        ┌────────────────────┘              │
│                        ▼                                    │
│  ┌──────────────────────────────────┐                      │
│  │  CI/CD: ObservaAI check command  │                      │
│  │  → Auto-generate Grafana panels  │                      │
│  │  → Auto-create Prometheus alerts │                      │
│  │  → Post PR comments             │                      │
│  └──────────────┬───────────────────┘                      │
│                 │                                           │
│                 │  Dashboards & alerts now exist BEFORE     │
│                 │  the code reaches production              │
│                 ▼                                           │
│  ┌──────────────────────────────────┐                      │
│  │  Production: AutoResolve         │                      │
│  │  → Those alerts now fire         │                      │
│  │  → AI agent uses MCP to fix      │                      │
│  │  → Incident resolved in seconds  │                      │
│  └──────────────────────────────────┘                      │
└────────────────────────────────────────────────────────────┘
```

---

## 10. Security, Auth & Safety Mechanisms

### Authentication Chain

```
┌─────────────────────────────────────────────────────────────┐
│  AUTHENTICATION LAYERS                                       │
│                                                             │
│  Layer 1: Webhook Authentication                             │
│  ├── PagerDuty → HMAC-SHA256 signature verification         │
│  └── Prevents: Fake alerts triggering automation            │
│                                                             │
│  Layer 2: API Authentication                                 │
│  ├── Frontend → Authentik SSO (reverse proxy)               │
│  ├── API Keys → Bcrypt-hashed, rate-limited                 │
│  └── Prevents: Unauthorized dashboard/API access            │
│                                                             │
│  Layer 3: MCP Server Authentication                          │
│  ├── Kubernetes → kubeconfig or service account token       │
│  ├── GitHub → Personal access token (GITHUB_TOKEN)          │
│  ├── Grafana → Service account API key                      │
│  └── Prevents: Unauthorized infrastructure access           │
│                                                             │
│  Layer 4: Kubernetes RBAC                                    │
│  ├── Service account with minimal permissions               │
│  ├── Namespace isolation (can only access configured NS)    │
│  └── Prevents: Lateral movement across clusters             │
└─────────────────────────────────────────────────────────────┘
```

### Safety Gates for MCP Actions

```python
class SafetyGate:
    """Every MCP action passes through this before execution."""

    async def check(self, action: Action, settings: AgentSettings) -> Decision:

        # Gate 1: Is AI agent enabled at all?
        if not settings.ai_agent_enabled:
            return Decision.BLOCK("AI agent is disabled")

        # Gate 2: Is this action type allowed?
        if action.destructive and not settings.destructive_ops_enabled:
            return Decision.BLOCK("Destructive operations disabled")

        # Gate 3: Does confidence meet threshold?
        if action.confidence < settings.confidence_threshold:
            return Decision.REQUIRE_APPROVAL(
                f"Confidence {action.confidence}% below threshold "
                f"{settings.confidence_threshold}%"
            )

        # Gate 4: Mode-based decision
        match settings.mode:
            case "plan":
                return Decision.REPORT_ONLY()
            case "approval":
                return Decision.REQUIRE_APPROVAL()
            case "yolo":
                return Decision.ALLOW()

        # Gate 5: Namespace check
        if action.namespace not in settings.allowed_namespaces:
            return Decision.BLOCK(f"Namespace {action.namespace} not allowed")

        # Gate 6: Dry-run mode
        if settings.dry_run_mode:
            return Decision.DRY_RUN(f"Would execute: {action}")
```

### What Each Safety Setting Controls

| Setting | Default | What It Does |
|---------|---------|--------------|
| `AI_AGENT_ENABLED` | `true` | Master kill switch — disables all AI automation |
| `K8S_ENABLE_DESTRUCTIVE_OPERATIONS` | `false` | Blocks pod deletes, scaling, resource changes |
| `CONFIDENCE_THRESHOLD` | `70` | Actions below this % need human approval |
| `AI_MODE` | `plan` | plan=read-only, approval=human-gated, yolo=full-auto |
| `DRY_RUN_MODE` | `false` | Log what *would* happen without executing |
| `K8S_NAMESPACE` | `default` | Restrict MCP to specific namespace(s) |
| `MAX_ACTIONS_PER_INCIDENT` | `5` | Prevent runaway automation |

### Audit Trail

Every MCP tool call is logged:

```json
{
  "timestamp": "2024-01-15T10:23:12Z",
  "incident_id": "INC-042",
  "tool": "kubernetes.pods_delete",
  "arguments": {"name": "checkout-api-7b9f", "namespace": "prod"},
  "decision": "auto_executed",
  "confidence": 92,
  "mode": "yolo",
  "result": "success",
  "user_id": 1,
  "agent_session": "sess_abc123"
}
```

---

## 11. What Happens When MCP is Unavailable

The system is designed with **graceful degradation** at every layer:

```
Scenario: Kubernetes MCP Server fails to start
┌─────────────────────────────────────────────────────────────┐
│                                                             │
│  Attempt 1: Agno + MCP (kubernetes_agno_mcp.py)             │
│  └── FAILED: npx kubernetes-mcp-server timeout              │
│                                                             │
│  Attempt 2: STDIO MCP (kubernetes_mcp_stdio.py)             │
│  └── FAILED: Same underlying server, same failure           │
│                                                             │
│  Attempt 3: Direct kubectl (kubernetes_direct.py)            │
│  └── SUCCESS: kubectl binary available, kubeconfig valid    │
│       → Execute commands directly via subprocess             │
│       → AI still gets context, just slower                   │
│                                                             │
│  If ALL fail:                                                │
│  └── AI analysis continues WITHOUT live K8s context          │
│      → Lower confidence scores (can't verify pod status)     │
│      → Mode automatically switches to APPROVAL               │
│      → Human notified: "K8s integration unavailable"         │
│                                                             │
└─────────────────────────────────────────────────────────────┘
```

### Fallback Priority

```
1. Agno MCP (full featured, AI-native)
   ↓ if unavailable
2. STDIO MCP (direct protocol, no framework)
   ↓ if unavailable
3. Direct subprocess (kubectl/curl commands)
   ↓ if unavailable
4. Analysis without live context (reduced confidence)
   + Force APPROVAL mode
   + Alert human operator
```

---

## 12. Adding a New MCP Integration

The system is designed for extensibility. To add a new MCP server (e.g., Datadog, AWS CloudWatch):

### Step 1: Create Integration File

```python
# backend/src/oncall_agent/mcp_integrations/datadog_mcp.py

from .base import MCPIntegration

class DatadogMCPIntegration(MCPIntegration):
    """Datadog MCP server integration for APM metrics and traces."""

    MCP_COMMAND = "npx"
    MCP_ARGS = ["-y", "@datadog/mcp-server"]

    async def connect(self):
        """Spawn Datadog MCP server as subprocess."""
        self.server = await self.spawn_mcp_server(
            command=self.MCP_COMMAND,
            args=self.MCP_ARGS,
            env={
                "DD_API_KEY": self.config.datadog_api_key,
                "DD_APP_KEY": self.config.datadog_app_key
            }
        )
        await self.verify_connection()

    async def fetch_context(self, context_type, **kwargs):
        """Fetch monitoring context from Datadog."""
        if context_type == "apm_traces":
            return await self.server.call_tool("traces_search", kwargs)
        elif context_type == "metrics":
            return await self.server.call_tool("metrics_query", kwargs)

    async def execute_action(self, action, params):
        """Execute Datadog actions (create monitor, mute alert, etc.)."""
        return await self.server.call_tool(action, params)

    async def health_check(self):
        """Verify Datadog MCP server is responsive."""
        tools = await self.server.call("tools/list")
        return len(tools) > 0
```

### Step 2: Register in Agent Configuration

```python
# In agent config or startup
from mcp_integrations.datadog_mcp import DatadogMCPIntegration

integrations = {
    "kubernetes": KubernetesAgnoMCPIntegration(config),
    "github": GitHubMCPIntegration(config),
    "grafana": GrafanaMCPIntegration(config),
    "datadog": DatadogMCPIntegration(config),   # ← new
}
```

### Step 3: Add to Agno Agent Tools

```python
agent = Agent(
    model=Claude(id="claude-sonnet-4-5-20250929"),
    tools=[k8s_mcp, github_mcp, grafana_mcp, datadog_mcp],  # ← added
)
```

That's it. The Agno framework auto-registers the new tools with Claude, and the AI agent can now call Datadog tools during incident analysis.

---

## Summary: How Everything Connects

```
┌─────────────────────────────────────────────────────────────────────┐
│                                                                     │
│   DEVELOPER (IDE)           PRODUCTION (Server)         EXTERNAL    │
│                                                                     │
│   ┌──────────┐             ┌──────────────────┐                     │
│   │ Cursor   │──MCP STDIO──│ ObservaAI        │                    │
│   │ IDE      │             │ MCP Server       │──── GitHub API     │
│   └──────────┘             │ (search_repo,    │                    │
│                            │  get_pr_details) │                    │
│                            └──────────────────┘                     │
│                                                                     │
│   ┌──────────┐             ┌──────────────────┐                     │
│   │PagerDuty │──Webhook────│ AutoResolve      │                    │
│   │          │             │ Backend          │                    │
│   └──────────┘             │                  │                    │
│                            │  ┌────────────┐  │    ┌────────────┐  │
│   ┌──────────┐             │  │ Agno Agent │  │    │ Kubernetes │  │
│   │ Browser  │──SSE────────│  │ (Claude)   │──┼────│ MCP Server │──┼── K8s API
│   │Dashboard │             │  │            │  │    └────────────┘  │
│   └──────────┘             │  │  ┌──tools──┘  │    ┌────────────┐  │
│                            │  │  │            │    │ Grafana    │  │
│   ┌──────────┐             │  │  ├── k8s     │────│ MCP Server │──┼── Grafana
│   │  Slack   │◀─notify─────│  │  ├── grafana │    └────────────┘  │
│   │          │             │  │  ├── github  │    ┌────────────┐  │
│   └──────────┘             │  │  └── notion  │────│ GitHub     │  │
│                            │  │              │    │ MCP Server │──┼── GitHub API
│                            │  └──────────────┘    └────────────┘  │
│                            │         │                             │
│                            │  ┌──────▼───────┐                     │
│                            │  │ PostgreSQL   │                     │
│                            │  │ (incidents,  │                     │
│                            │  │  actions,    │                     │
│                            │  │  audit logs) │                     │
│                            │  └──────────────┘                     │
│                            └──────────────────┘                     │
│                                                                     │
└─────────────────────────────────────────────────────────────────────┘

Legend:
  ── MCP STDIO ──  = JSON-RPC 2.0 over stdin/stdout (MCP protocol)
  ── Webhook ────  = HTTPS POST with HMAC signature
  ── SSE ─────────  = Server-Sent Events (real-time streaming)
  ── notify ──────  = Slack webhook (HTTPS POST)
  ── K8s API ─────  = HTTPS to Kubernetes API server (port 6443)
```
