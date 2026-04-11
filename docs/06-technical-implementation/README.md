# 6. Technical Implementation

[← Back to Index](../README.md) | [Prev: AI Engineering](../05-ai-engineering/README.md) | [Next: Data Model →](../07-data-model/README.md)

---

## 6.1 ObservaAI — Tech Stack

| Layer | Technology | Version |
|-------|-----------|---------|
| Language | Go | 1.24 |
| CLI Framework | Cobra + Viper | v1.9.1 / v1.19.0 |
| GitHub Integration | go-github | v53.2.0 |
| Auth | OAuth2 | v0.18.0 |
| AI | Claude API (Anthropic) | Latest |
| Embeddings | PyTorch + CodeGen | 350M-mono |
| Monitoring | Prometheus Client | Latest |
| Dashboards | Grafana HTTP API | v9+ |
| Alerts | Prometheus Alertmanager | v0.25+ |
| APM | Datadog API Client | v1.16.0 |
| IDE Protocol | MCP (JSON-RPC) | v1.0 |

**CLI Commands:**

```bash
# Analyze PR for observability gaps
observaai check --repo owner/repo --pr 123

# Generate monitoring dashboards from code analysis
observaai dashboard --create-all

# Create alert rules based on code changes
observaai alerts --create

# Interactive chat with codebase context
observaai chat
```

## 6.2 AutoResolve — Tech Stack

### Backend

| Layer | Technology | Version |
|-------|-----------|---------|
| Language | Python | 3.11+ |
| Framework | FastAPI | 0.115+ |
| Server | Uvicorn | 0.34+ |
| AI SDK | Anthropic | 0.54+ |
| AI Proxy | LiteLLM | Latest |
| Agent Framework | Agno | 1.6+ |
| MCP | mcp protocol | 1.0 |
| Database | PostgreSQL (Neon) | 16 |
| DB Driver | asyncpg | 0.30+ |
| ORM | SQLAlchemy | 2.0+ |
| Streaming | sse-starlette | 2.3+ |
| HTTP | httpx | 0.28+ |
| Validation | Pydantic | 2.11+ |
| Encryption | cryptography | 45+ |
| Metrics | prometheus-client | 0.21+ |

### Frontend

| Layer | Technology | Version |
|-------|-----------|---------|
| Framework | Next.js (App Router) | 15.x |
| UI Library | React | 19.1 |
| Language | TypeScript | 5.8+ |
| Styling | TailwindCSS | 4.1 |
| Components | Radix UI / shadcn | Latest |
| DB ORM | Drizzle | 0.43+ |
| State | React Query (TanStack) | 5.x |
| Charts | Recharts | 2.15+ |
| Real-time | SSE (fetch-based) | Native |
| Payments | Stripe | 12.2+ |

## 6.3 API Design

**Key Endpoints (AutoResolve Backend):**

| Endpoint | Method | Purpose |
|----------|--------|---------|
| `/health` | GET | Health check |
| `/webhook/pagerduty` | POST | Alert ingestion (HMAC-verified) |
| `/api/v1/agent/analyze` | POST | Trigger AI analysis |
| `/api/v1/agent/config` | GET/POST | Agent mode configuration |
| `/api/v1/agent-logs/stream` | GET (SSE) | Real-time analysis streaming |
| `/api/v1/incidents` | GET/POST | Incident CRUD |
| `/api/v1/incidents/{id}` | GET/PUT | Incident detail & update |
| `/api/v1/incidents/{id}/approve` | POST | Approve pending actions |
| `/api/v1/integrations` | GET/POST | Integration management |
| `/api/v1/settings/agent` | GET/POST | AI mode settings |
| `/api/v1/analytics` | GET | Automation efficiency metrics |
| `/api/v1/monitoring` | GET | System monitoring data |
