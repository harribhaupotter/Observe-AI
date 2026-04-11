# 5. AI Engineering & Tool Selection

[← Back to Index](../README.md) | [Prev: System Architecture](../04-system-architecture/README.md) | [Next: Technical Implementation →](../06-technical-implementation/README.md)

---

## 5.1 LLM Selection & Integration

| Component | Model | Purpose | Why This Choice |
|-----------|-------|---------|-----------------|
| ObservaAI | Claude API (direct) | Code analysis, dashboard design, alert rule generation | Deep code understanding, structured JSON output |
| AutoResolve | Claude via LiteLLM proxy | Incident analysis, remediation planning | Model routing flexibility, cost optimization |
| Embeddings | Salesforce CodeGen 350M | Code similarity search | Lightweight, runs locally, no API cost |

## 5.2 MCP (Model Context Protocol) — Key Innovation

MCP is the protocol that gives our AI agents **real access to live infrastructure**, not just text descriptions.

```
┌──────────────────────────────────────────────────┐
│                Claude AI Agent                    │
│                                                  │
│  "Pod checkout-api-7b9f is in CrashLoopBackOff. │
│   Let me check the logs and recent events."      │
│                                                  │
│  Tool calls:                                     │
│  ├─ kubernetes.pods_log(name="checkout-api-7b9f")│
│  ├─ kubernetes.events_list(namespace="prod")     │
│  └─ grafana.query(metric="cpu_usage_5m")         │
└──────────────────────────────────────────────────┘
         │              │              │
         ▼              ▼              ▼
   ┌──────────┐  ┌──────────┐  ┌──────────┐
   │ K8s MCP  │  │ K8s MCP  │  │Grafana   │
   │ Server   │  │ Server   │  │MCP Server│
   │(pods_log)│  │(events)  │  │(query)   │
   └──────────┘  └──────────┘  └──────────┘
```

**MCP Integrations Implemented:**

| MCP Server | Tools Available | Use Case |
|------------|----------------|----------|
| `kubernetes-mcp-server` | pods_list, pods_get, pods_log, pods_delete, deployments_scale, events_list | Infrastructure remediation |
| `github-mcp-server` | search_repos, get_pr_details, create_issue | Change correlation |
| `grafana-mcp-server` | query_metrics, list_dashboards | Metric context |
| Notion Direct API | create_page, update_database | Incident documentation |

## 5.3 Agent Framework — Agno

The Agno framework provides structured LLM agent execution with:
- **Tool registration** — MCP tools automatically available to Claude
- **Conversation management** — Multi-turn reasoning for complex incidents
- **Error handling** — Graceful fallback when MCP servers are unavailable
- **Streaming** — Real-time output for long-running analyses

## 5.4 Prompt Engineering Quality

**ObservaAI Prompt Design:**
```
System: You are an observability expert analyzing code changes.
Context: PR diff, existing dashboards, alert rules, PRD requirements
Constraints:
  - Only suggest changes visible in the diff
  - Do not recommend new imports or functions
  - Output structured JSON with file, line, suggestion
Temperature: 0.3 (low creativity, high consistency)
Max tokens: 4000
```

**AutoResolve Prompt Design:**
```
System: You are an SRE agent analyzing a production incident.
Context: Alert data, Kubernetes pod status, logs, Grafana metrics
Constraints:
  - Classify root cause with confidence percentage
  - List specific remediation actions
  - Flag destructive operations separately
  - Always recommend monitoring post-action
Output: Structured analysis with summary, root_cause, impact,
        recommendations, confidence_score
```

## 5.5 Handling Hallucinations & Errors

| Risk | Mitigation |
|------|-----------|
| AI suggests non-existent Kubernetes resources | MCP tools validate resource existence before action |
| AI over-confident in destructive actions | Confidence threshold (default 70%) + destructive ops disabled by default |
| AI hallucinates alert patterns | Deterministic resolver handles known patterns first; AI only for novel cases |
| AI returns malformed JSON | Regex-based parsing with fallback + Pydantic validation |
| MCP server unavailable | Graceful degradation — analysis continues without live context |
| Rate limiting on AI API | LiteLLM proxy handles retry logic and model fallback |
