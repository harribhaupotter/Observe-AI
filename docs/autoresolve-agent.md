# The AutoResolve agent

What happens between an alert arriving and an analysis appearing on the dashboard. The code is `trigger_ai_analysis` in `AutoResolve/core_api/src/endpoints/routers/incidents.py`.

## Pipeline

```mermaid
sequenceDiagram
  participant A as Alert source
  participant API as core_api
  participant K as Kubernetes
  participant P as Prometheus
  participant G as Gemini
  participant S as Slack
  A->>API: POST /api/v1/incidents/
  API-->>A: 200 incident (stored in PostgreSQL)
  Note over API: background task, progress streamed over SSE
  API->>K: Phase 1: pod status (find live pod)
  API->>K: Phase 2: logs, events, deployment, limits... (by strategy)
  API->>P: Phase 2: service metrics, firing alerts
  alt YOLO mode on and strategy has a fix
    API->>K: Phase 3: apply fix
    API->>K: verify the fix
  end
  API->>S: alert with strategy and fix result (critical / high)
  API->>G: Phase 4: evidence → root cause, impact, actions
  Note over API: analysis saved, dashboard updates
```

Nothing runs if AI analysis is switched off (by `AI_AGENT_ENABLED=false` or the dashboard toggle). The incident is still stored.

### Phase 1: triage

The agent resolves which pod to look at: the `pod_name` from the alert metadata if that pod still exists, otherwise a pod in the namespace whose name starts with the service name, preferring one that is crashing. It then reads the pod's status, giving the **pod reason** (`CrashLoopBackOff`, `OOMKilled`, `ImagePullBackOff`, ...).

### Phase 2: strategy and evidence

The strategy decides which tools run. Real cluster state wins; alert metadata is used when the cluster cannot say what is wrong.

| Strategy | Chosen when | Evidence gathered | Fix in YOLO mode |
|---|---|---|---|
| `escalation` | `auto_fix_attempts ≥ 2` or `restart_count ≥ 10` in metadata | logs, events, deployment, metrics, alerts | Post an escalation to Slack (runs in any mode) |
| `crash` | pod reason `CrashLoopBackOff` or `Error` | logs, events, deployment, metrics, alerts | Restart the pod |
| `oom` | pod reason `OOMKilled` | metrics, resource limits, node status, events, deployment | Restart the pod |
| `image` | pod reason `ImagePullBackOff`, `ErrImagePull`, `InvalidImageName` | events, deployment, alerts | None: needs a human |
| `cpu_high` | `cpu_percent ≥ 90` | metrics, HPA, resource limits, deployment, alerts | Scale the deployment to 5 replicas |
| `disk_full` | `disk_percent ≥ 90` | node status, logs, events, deployment, alerts | Delete old log files in the pod (`kubectl exec`) |
| `api_failure` | `http_status = 500` or `error_rate_percent ≥ 20` | service endpoints, logs, events, deployment, alerts | Point the Service at `<service>-fallback` (`kubectl patch`) |
| `perf` | anything else | metrics, alerts, deployment | None |

Each tool call is recorded with its parameters, result, duration and **source**:

- `real`: read from the cluster.
- `prometheus`: read from Prometheus.
- `action`: a remediation command.
- `simulated`: the cluster could not be reached, so a read-only tool returned a stand-in based on the alert metadata. This keeps demos working without a cluster and is always labelled.
- `unavailable`: Prometheus could not answer.

Remediation tools are never simulated: if a fix fails, it is reported as failed.

### Phase 3: fix and verify (YOLO mode only)

With YOLO mode off, the agent logs that it is not applying the fix and moves on; the analysis says what it would have done. With YOLO mode on, it applies the fix from the table above and then runs a real check (for example, are the restarted pod's containers ready, did the deployment reach its replica count) and records whether the fix worked.

### Slack alert

For critical and high incidents, a Slack message goes out after Phase 3 with the strategy, the fix applied (if any) and whether verification passed. Any incident can also be shared from its page in the dashboard.

### Phase 4: analysis

All evidence goes to Gemini with a prompt asking for a summary, root cause, impact, recommended actions (`immediate`, `investigation`, `long_term`) and a confidence score as JSON. Each call is traced in Langfuse when keys are configured.

If Gemini fails (no key, quota, unknown model), a **rule-based fallback** builds the analysis from the same evidence. The saved analysis records which one produced it (`analysis_source`: `gemini` or `rule_based_fallback`), the model and the error, and the dashboard shows this on every analysis.

## Safety model

Changing a cluster needs **all** of these to allow it:

1. **`K8S_ENABLE_DESTRUCTIVE_OPERATIONS=true`** in the server environment. This is the ceiling. It is checked inside every tool that changes the cluster (restart, scale, log cleanup, traffic switch), for both automatic and manual actions.
2. For **automatic** fixes, **YOLO mode** (elite mode) must be on. It is off by default and stored in PostgreSQL (`agent_settings`). Turning it on from the dashboard needs a confirmation.
3. For **manual** fixes (Restart pod, Scale deployment on the incident page), an operator clicks and confirms. The result, success or failure, goes on the incident timeline.

**Emergency stop** switches AI analysis and YOLO mode off in one call. If the agent settings cannot be read, the agent assumes YOLO mode is off.

The MCP server has its own, separate gate: `MCP_ALLOW_CLUSTER_CHANGES=true` (see [mcp.md](mcp.md)).

## Live log

Every step is pushed to an in-memory stream and served as Server-Sent Events at `GET /api/v1/agent-logs/stream` (optionally `?anomaly_identifier=<id>`). Each event is a JSON object with `timestamp`, `level` (`INFO`, `WARNING`, `ERROR`, `SUCCESS`, `ALERT`), `message`, `stage` and `progress`. Heartbeats are sent every 30 seconds.
