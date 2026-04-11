# 4. System Architecture

[← Back to Index](../README.md) | [Prev: AI Problem Solving](../03-ai-problem-solving/README.md) | [Next: AI Engineering →](../05-ai-engineering/README.md)

---

## 4.1 High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────────┐
│                         EXTERNAL SYSTEMS                            │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐           │
│  │ GitHub   │  │PagerDuty │  │Kubernetes│  │ Grafana  │           │
│  │ (PRs)    │  │(Webhooks)│  │(Clusters)│  │(Metrics) │           │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘           │
└───────┼──────────────┼──────────────┼──────────────┼────────────────┘
        │              │              │              │
        ▼              ▼              ▼              ▼
┌───────────────┐  ┌──────────────────────────────────────────────────┐
│  ObservaAI    │  │              AutoResolve                         │
│  (Go CLI)     │  │  ┌─────────────────────────────────────────┐    │
│               │  │  │  FastAPI Backend (Python)                │    │
│ ┌───────────┐ │  │  │  ├─ Webhook Handlers                    │    │
│ │ PR Check  │ │  │  │  ├─ AI Agent Layer                      │    │
│ │ Dashboard │ │  │  │  │  ├─ EnhancedOncallAgent              │    │
│ │ Alerts    │ │  │  │  │  ├─ AgentExecutor                    │    │
│ │ Chat      │ │  │  │  │  └─ ApprovalManager                  │    │
│ └───────────┘ │  │  │  ├─ MCP Integrations                    │    │
│               │  │  │  │  ├─ Kubernetes MCP                   │    │
│ ┌───────────┐ │  │  │  │  ├─ GitHub MCP                      │    │
│ │Claude API │ │  │  │  │  ├─ Grafana MCP                     │    │
│ │ LLM Layer │ │  │  │  │  └─ Notion Direct                   │    │
│ └───────────┘ │  │  │  ├─ Services Layer                      │    │
│               │  │  │  │  ├─ IncidentService                  │    │
│ ┌───────────┐ │  │  │  │  ├─ AnalysisService                 │    │
│ │ GitHub    │ │  │  │  │  └─ SlackNotifier                   │    │
│ │ API       │ │  │  │  └─ Strategies                          │    │
│ └───────────┘ │  │  │     ├─ KubernetesResolver               │    │
│               │  │  │     └─ DeterministicResolver             │    │
│ ┌───────────┐ │  │  └─────────────────────────────────────────┘    │
│ │ Dashboard │ │  │                                                  │
│ │ APIs      │ │  │  ┌─────────────────────────────────────────┐    │
│ │(Grafana/  │ │  │  │  Next.js Frontend (React 19)            │    │
│ │ Datadog)  │ │  │  │  ├─ Real-time Dashboard                 │    │
│ └───────────┘ │  │  │  ├─ Incident Management                 │    │
│               │  │  │  ├─ AI Control Panel                    │    │
│ ┌───────────┐ │  │  │  ├─ Integration Setup                  │    │
│ │ Alert     │ │  │  │  ├─ Analytics & Reports                 │    │
│ │ APIs      │ │  │  │  └─ SSE Live Streaming                  │    │
│ │(Prometheus│ │  │  └─────────────────────────────────────────┘    │
│ │ /Datadog) │ │  │                                                  │
│ └───────────┘ │  │  ┌─────────────────────────────────────────┐    │
└───────────────┘  │  │  PostgreSQL (Neon)                       │    │
                   │  │  ├─ Incidents & Analysis                 │    │
                   │  │  ├─ Actions & Logs                       │    │
                   │  │  ├─ User Settings                        │    │
                   │  │  └─ Integration Credentials              │    │
                   │  └─────────────────────────────────────────┘    │
                   └──────────────────────────────────────────────────┘
```

## 4.2 Data Flow — End-to-End Automation

```
[1] Code Change (PR)
    │
    ├── ObservaAI analyzes diff
    │   ├── Detects missing observability (logging, metrics, tracing)
    │   ├── Generates Grafana dashboards automatically
    │   ├── Creates Prometheus/Datadog alert rules
    │   └── Posts inline PR comments with suggestions
    │
[2] Production Incident Occurs
    │
    ├── PagerDuty fires webhook → AutoResolve
    │   ├── Signature verification & payload parsing
    │   ├── Incident stored in PostgreSQL
    │   └── AI Agent triggered (background task)
    │
[3] AI Analysis Phase
    │
    ├── Alert type detection (CPU, disk, API, pod crash, etc.)
    ├── Context fetching via MCP:
    │   ├── Kubernetes: pod status, logs, events, resource limits
    │   ├── Grafana: metric trends, anomaly detection
    │   └── GitHub: recent deployments, related PRs
    ├── Claude AI analyzes context + generates remediation plan
    └── Confidence score assigned to each proposed action
    │
[4] Decision & Action Phase
    │
    ├── PLAN Mode → Analysis only, no execution
    ├── APPROVAL Mode → User approves/rejects each action
    └── YOLO Mode → Auto-execute if confidence > threshold
    │
[5] Execution Phase
    │
    ├── Kubernetes actions: restart pods, scale deployments, adjust limits
    ├── Service actions: clear caches, toggle feature flags
    ├── Notification: Slack message, PagerDuty acknowledge/resolve
    └── Fallback: switch to backup service (API failure scenario)
    │
[6] Resolution & Reporting
    │
    ├── Incident status updated (resolved/escalated)
    ├── Full timeline recorded (detection → action → resolution)
    ├── Dashboard updated in real-time via SSE
    └── Report generated (JSON/Markdown) with RCA
```
