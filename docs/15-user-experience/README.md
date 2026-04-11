# 15. User Experience Design

[← Back to Index](../README.md) | [Prev: Business Impact](../14-business-impact/README.md) | [Next: Project Structure →](../16-project-structure/README.md)

---

## 15.1 Frontend Pages

| Page | Purpose | Key Features |
|------|---------|-------------|
| **Dashboard** | Overview of system health | Active incidents, AI status, alert usage, recent actions |
| **Incidents** | List all incidents | Sortable/filterable table, severity badges, status indicators |
| **Incident Detail** | Deep dive into single incident | 7-tab analysis view, live SSE logs, action approval buttons |
| **AI Control** | Configure AI behavior | Mode selector, confidence slider, toggle switches |
| **Settings** | User & integration config | PagerDuty setup, Kubernetes connection, Slack webhook |
| **Integrations** | Manage external services | Setup wizards, health status, credential management |
| **Analytics** | Automation efficiency | Charts (Recharts), MTTR trends, alert distribution |
| **Monitoring** | System health | Prometheus metrics, Grafana embeds |

## 15.2 Key UX Decisions

- **Real-time feedback**: SSE streaming shows AI reasoning live as it analyzes
- **Progressive disclosure**: Dashboard → Incident list → Incident detail → Raw data
- **Minimal clicks**: One-click approve/reject for pending actions
- **Clear status indicators**: Color-coded severity (red/orange/yellow/blue)
- **Mobile-friendly**: Responsive layout for on-call engineers on phones
- **Dark mode support**: Reduced eye strain for late-night on-call

## 15.3 Onboarding Flow

```
Step 1: Connect PagerDuty (webhook URL + API key)
Step 2: Connect Kubernetes (kubeconfig or service account)
Step 3: Set AI mode (recommended: APPROVAL for first week)
Step 4: Send test alert → Watch AI analyze in real-time
Step 5: Graduate to YOLO mode after confidence builds
```
