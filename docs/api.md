# AutoResolve API

Base URL `http://localhost:8000`. Interactive documentation with request and response schemas is served at `/docs` (OpenAPI at `/openapi.json`). There is no authentication; run the API on localhost or behind an authenticating proxy.

## Sending alerts: the incident webhook

```http
POST /api/v1/incidents/
Content-Type: application/json
```

```json
{
  "title": "checkout pods crash looping",
  "description": "CrashLoopBackOff on checkout",
  "severity": "critical",
  "service_name": "checkout",
  "alert_source": "prometheus",
  "metadata": {
    "namespace": "shop",
    "pod_name": "checkout-7c9f-abcde"
  }
}
```

| Field | Required | Notes |
|---|---|---|
| `title` | yes | |
| `description` | yes | |
| `severity` | yes | `low`, `medium`, `high`, `critical` |
| `service_name` | yes | Deployment or service name; used to find pods |
| `alert_source` | no | Free text, default `manual` |
| `metadata` | no | `namespace`, `pod_name`, `deployment`; and, to steer the strategy when the cluster cannot say what is wrong: `cpu_percent`, `disk_percent`, `error_rate_percent`, `http_status`, `restart_count`, `auto_fix_attempts` |

The response is the stored incident. If AI analysis is on, the investigation starts in the background; poll `GET /api/v1/incidents/{id}/analysis` or follow the SSE stream.

To connect an existing alerting tool, point a webhook contact point at this URL with a template that produces the body above.

## Incidents

| Method and path | Purpose |
|---|---|
| `GET /api/v1/incidents/` | List. Query: `status`, `severity`, `service`, `page`, `page_size` (≤ 100), `sort_by` (`created_at`, `updated_at`, `severity`), `sort_order` |
| `GET /api/v1/incidents/{id}` | One incident with its timeline |
| `PATCH /api/v1/incidents/{id}` | Update `status`, `assignee` or `notes` |
| `DELETE /api/v1/incidents/{id}` | Delete the incident and its analysis (204) |
| `POST /api/v1/incidents/{id}/acknowledge?user=` | Acknowledge |
| `POST /api/v1/incidents/{id}/resolve?resolution=&user=` | Resolve |
| `POST /api/v1/incidents/{id}/actions` | Run an action, body `{"action_type": "restart_pod" \| "scale_deployment", "parameters": {"replicas": 3}, "user": "..."}`. Runs against the cluster (subject to `K8S_ENABLE_DESTRUCTIVE_OPERATIONS`); the result is added to the timeline. Other action types are recorded only. |
| `GET /api/v1/incidents/{id}/analysis` | The analysis, or `{"status": "pending"}` while it runs |
| `GET /api/v1/incidents/{id}/timeline` | Timeline events |
| `GET /api/v1/incidents/{id}/related` | Other incidents for the same service |
| `POST /api/v1/incidents/{id}/share/slack` | Post the analysis to Slack |
| `GET /api/v1/incidents/{id}/report/markdown`, `/report/json` | Downloadable report |

## Agent controls

| Method and path | Purpose |
|---|---|
| `GET /api/v1/agent/status` | Health and active integrations |
| `GET`, `PUT /api/v1/agent/config` | Agent mode: `plan` (default, recommend only) or `elite` (YOLO mode, apply fixes). Body `{"mode": "elite"}` |
| `GET`, `POST /api/v1/agent/toggle?enabled=true` | AI analysis on or off (cannot override `AI_AGENT_ENABLED=false`) |
| `POST /api/v1/agent/emergency-stop` | Turn off AI analysis and YOLO mode |
| `GET /api/v1/agent-logs/stream?anomaly_identifier=` | Server-Sent Events: live agent log, all incidents or one |

## Dashboard data and integrations

| Method and path | Purpose |
|---|---|
| `GET /api/v1/dashboard/stats` | Totals, open by severity, resolved today, mean time to resolve, health score |
| `GET /api/v1/dashboard/activity-feed?limit=` | Recent timeline events across incidents |
| `GET /api/v1/dashboard/severity-distribution` | Count per severity |
| `GET /api/v1/integrations/` | Live status of Gemini, Kubernetes, Prometheus, Grafana, Slack, Langfuse |
| `POST /api/v1/integrations/{name}/test` | Run one check now; returns `success`, `message`, `latency_ms` |

## Service endpoints

`GET /health` (used by Docker health checks), `GET /metrics` (Prometheus metrics for the API itself), `GET /`.

## Demo data

`/api/v1/analytics/*`, `/api/v1/monitoring/*`, `/api/v1/security/*` and `/api/v1/settings/*` return sample data for demonstrations. Their responses carry `X-Data-Source: demo` and they are tagged `demo data` in the OpenAPI docs. The dashboard does not use them.
