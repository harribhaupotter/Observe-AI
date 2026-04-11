# 13. Deployment & Infrastructure

[← Back to Index](../README.md) | [Prev: Security](../12-security/README.md) | [Next: Business Impact →](../14-business-impact/README.md)

---

## 13.1 Container Architecture

**ObservaAI Dockerfile (Multi-stage):**
```
Stage 1: Go 1.24-alpine → Build binary
Stage 2: Python 3.11-slim → Install ML dependencies
Stage 3: Alpine → Minimal runtime (non-root, UID 1001)
```

**AutoResolve Docker Compose:**
```yaml
services:
  postgres:     # PostgreSQL 16-alpine (data persistence)
  backend:      # FastAPI + AI agents + MCP servers
  frontend:     # Next.js 15 (React 19)
  nginx:        # Reverse proxy + SSL termination
  prometheus:   # Metrics collection
  grafana:      # Monitoring dashboards
  alertmanager: # Alert routing
```

## 13.2 Kubernetes Deployment

**ObservaAI K8s Manifests:**
```
k8s/
├── namespace.yaml          # Dedicated namespace
├── deployment.yaml         # 3 replicas, rolling updates
├── service.yaml            # ClusterIP service
├── ingress.yaml            # External access
├── hpa.yaml                # Auto-scaling (CPU/memory)
├── configmap.yaml          # Non-sensitive config
├── secret.yaml             # API keys (encrypted)
├── serviceaccount.yaml     # RBAC
├── networkpolicy.yaml      # Traffic control
└── kustomization.yaml      # Kustomize overlay
```

**Resource Limits:**
```yaml
resources:
  requests:
    memory: "256Mi"
    cpu: "100m"
  limits:
    memory: "512Mi"
    cpu: "500m"
```

## 13.3 CI/CD Pipeline

**GitHub Actions Workflows:**

| Workflow | Trigger | Actions |
|----------|---------|---------|
| PR Analysis | PR open/sync | Build → Run observability check → Post comments |
| Dashboard Creation | PR comment `/create dashboard` | Parse command → Generate dashboard |
| Alert Creation | PR comment `/create alert` | Parse command → Generate alert rules |
| Backend Deploy | Push to main | Build → Test → Docker push → Deploy |
| Frontend Deploy | Push to main | Build → Test → Docker push → Deploy |

**Jenkins Pipeline (Alternative):**
```
Checkout → Parallel(Go lint, Python lint, Security scan)
         → Parallel(Go build, Docker build)
         → Test(Unit + Integration)
         → Push(Docker registry)
         → Deploy(Kubernetes via Kustomize)
```

## 13.4 Monitoring Stack

```
┌──────────────┐     ┌──────────────┐     ┌──────────────┐
│  Application │────▶│  Prometheus  │────▶│   Grafana    │
│  Metrics     │     │  (Scrape)    │     │  (Visualize) │
└──────────────┘     └──────┬───────┘     └──────────────┘
                            │
                     ┌──────▼───────┐
                     │ AlertManager │
                     │  (Route)     │
                     └──────┬───────┘
                            │
                     ┌──────▼───────┐
                     │   Slack /    │
                     │  PagerDuty   │
                     └──────────────┘
```
