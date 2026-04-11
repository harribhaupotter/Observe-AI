# 16. Project Structure & Codebase Layout

[← Back to Index](../README.md) | [Prev: User Experience](../15-user-experience/README.md) | [Next: Innovation →](../17-innovation/README.md)

---

## 16.1 ObservaAI — Directory Structure

```
observaai/
├── .github/
│   └── workflows/
│       ├── pr-trigger.yml              # Auto-analyze PRs on open/sync
│       ├── comment-trigger.yml         # Respond to /observaai commands
│       ├── dashboard-creation.yml      # Dashboard creation workflow
│       └── alert-creation.yml          # Alert creation workflow
│
├── cmd/                                # CLI commands (Cobra)
│   ├── root.go                         # Root command, global flags, config
│   ├── check.go                        # PR observability analysis
│   ├── dashboard.go                    # Dashboard generation command
│   ├── alerts.go                       # Alert rule creation command
│   └── chat.go                         # Interactive AI chat command
│
├── config/                             # Configuration management
│   ├── config.go                       # Config structs, Viper loading
│   └── mcp.go                          # MCP protocol definitions
│
├── llm/                                # Claude AI integration
│   ├── llm.go                          # API calls (observability, dashboards, alerts)
│   ├── prompt.go                       # Prompt engineering templates
│   └── embedding.go                    # Code embeddings (CodeGen model)
│
├── github/                             # GitHub API integration
│   ├── github.go                       # Client init, PR fetching, diff parsing
│   ├── post_comments.go               # Inline PR comments & summary
│   └── get_suggestions.go             # Retrieve previous suggestions
│
├── dashboard/                          # Dashboard generation
│   ├── grafana.go                      # Grafana dashboard creation via API
│   ├── amplitude.go                    # Amplitude dashboard creation
│   └── datadog.go                      # Datadog dashboard creation
│
├── alerts/                             # Alert rule management
│   ├── prometheus.go                   # Prometheus alert YAML generation
│   ├── datadog.go                      # Datadog monitor creation
│   ├── prometheus.yml                  # Prometheus server config
│   └── prometheus/
│       └── rules/                      # Alert rule definitions
│           ├── observaai_alerts.yml
│           ├── claude_api_alerts.yml
│           ├── prometheus_alerts.yml
│           └── datadog_alerts.yml
│
├── mcp/                                # MCP Protocol Server
│   └── server.go                       # JSON-RPC server for IDE integration
│
├── codegen/                            # Code embedding utilities (Python)
│   ├── codegen_embeddings.py           # Generate embeddings from code
│   └── codegen_query.py               # Query similar code files
│
├── utils/                              # Shared utilities
│   ├── utils.go                        # Helper functions, env, JSON parsing
│   ├── parse.go                        # LLM response parsing (regex)
│   └── alerts.go                       # Alert formatting utilities
│
├── k8s/                                # Kubernetes manifests
│   ├── namespace.yaml
│   ├── deployment.yaml                 # 3 replicas, rolling updates
│   ├── service.yaml
│   ├── ingress.yaml
│   ├── hpa.yaml                        # Horizontal Pod Autoscaler
│   ├── configmap.yaml
│   ├── secret.yaml
│   ├── serviceaccount.yaml
│   ├── networkpolicy.yaml
│   └── kustomization.yaml
│
├── jenkins/                            # Jenkins CI/CD
│   ├── Jenkinsfile.pr                  # PR-specific pipeline
│   └── vars/
│       └── buildObservaAI.groovy       # Shared pipeline library
│
├── main.go                             # Application entry point
├── go.mod                              # Go module dependencies
├── go.sum                              # Dependency checksums
├── Dockerfile                          # Multi-stage build (Go + Python + Alpine)
├── docker-compose.test.yml             # Test environment (app + Redis + Postgres + Prometheus + Grafana)
├── Jenkinsfile                         # Full CI/CD pipeline
├── env.template                        # Environment variables reference
├── requirements.txt                    # Python ML dependencies
├── prd.md                              # Product Requirements Document
├── README.md                           # Documentation
├── DEPLOYMENT.md                       # Deployment guide
├── LICENSE                             # MIT License
└── .gitignore
```

## 16.2 AutoResolve — Directory Structure

```
autoresolve/
├── .github/
│   └── workflows/
│       ├── deploy-backend.yml          # Backend CI/CD
│       └── deploy-frontend.yml         # Frontend CI/CD
│
├── backend/
│   ├── src/
│   │   └── oncall_agent/
│   │       ├── __init__.py
│   │       ├── config.py               # Pydantic settings (all env vars)
│   │       │
│   │       ├── agent.py                # Core AI agent
│   │       ├── agent_enhanced.py       # Enhanced agent (YOLO/Approval modes)
│   │       ├── agent_executor.py       # Kubernetes action executor
│   │       ├── agent_executor_mcp.py   # MCP-based execution
│   │       ├── enhanced_agent.py       # Alternative enhanced agent
│   │       ├── agno_kubernetes_agent.py # Agno framework K8s agent
│   │       ├── agno_github_agent.py    # Agno framework GitHub agent
│   │       ├── approval_manager.py     # Approval workflow logic
│   │       ├── remediation_pipeline.py # End-to-end remediation pipeline
│   │       ├── agent_commands.py       # Available command definitions
│   │       │
│   │       ├── api/                    # FastAPI API layer
│   │       │   ├── api.py              # Main app definition
│   │       │   ├── webhooks.py         # PagerDuty webhook handler
│   │       │   ├── log_streaming.py    # SSE real-time log streaming
│   │       │   ├── oncall_agent_trigger.py # Agent trigger logic
│   │       │   ├── dependencies.py     # Auth & DI
│   │       │   ├── schemas.py          # Pydantic request/response models
│   │       │   ├── models.py           # API data models
│   │       │   └── routers/
│   │       │       ├── agent.py        # /api/v1/agent/*
│   │       │       ├── agent_logs.py   # /api/v1/agent-logs/stream (SSE)
│   │       │       ├── incidents.py    # /api/v1/incidents/*
│   │       │       ├── integrations.py # /api/v1/integrations/*
│   │       │       ├── settings.py     # /api/v1/settings/*
│   │       │       ├── kubernetes_agno.py  # K8s operations
│   │       │       ├── dashboard.py    # Dashboard data endpoints
│   │       │       ├── analytics.py    # Analytics & efficiency
│   │       │       ├── monitoring.py   # System monitoring
│   │       │       ├── security.py     # Security endpoints
│   │       │       ├── api_keys.py     # API key management
│   │       │       ├── alert_tracking.py   # Alert usage tracking
│   │       │       ├── alert_crud.py   # Alert rule management
│   │       │       └── chaos.py        # Chaos engineering endpoints
│   │       │
│   │       ├── mcp_integrations/       # MCP tool integrations
│   │       │   ├── base.py             # Abstract MCPIntegration interface
│   │       │   ├── kubernetes_agno_mcp.py  # K8s via Agno (primary)
│   │       │   ├── kubernetes_mcp_stdio.py # K8s STDIO protocol
│   │       │   ├── kubernetes_direct.py    # Direct kubectl wrapper
│   │       │   ├── github_mcp.py       # GitHub integration
│   │       │   ├── github_agno_mcp.py  # GitHub via Agno
│   │       │   ├── grafana_mcp.py      # Grafana metrics
│   │       │   ├── notion_direct.py    # Notion database
│   │       │   └── placeholder.py      # Template for new integrations
│   │       │
│   │       ├── strategies/             # Resolution strategies
│   │       │   ├── kubernetes_resolver.py      # K8s remediation logic
│   │       │   └── deterministic_k8s_resolver.py # Pattern-based resolution
│   │       │
│   │       ├── services/               # Business logic & persistence
│   │       │   ├── incident_service.py     # Incident CRUD
│   │       │   ├── agent_settings_service.py # AI mode management
│   │       │   ├── dashboard_sync_service.py # Frontend data sync
│   │       │   ├── slack_notifier.py       # Slack notifications
│   │       │   ├── kubernetes_auth.py      # K8s authentication
│   │       │   ├── kubernetes_credentials.py # Credential storage
│   │       │   ├── api_key_service.py      # User API keys
│   │       │   ├── user_config.py          # User configuration
│   │       │   └── llm_validator.py        # LLM output validation
│   │       │
│   │       ├── security/               # Security utilities
│   │       │   └── encryption.py       # Credential encryption
│   │       │
│   │       ├── utils/                  # Shared utilities
│   │       │   └── logger.py           # Structured logging
│   │       │
│   │       ├── metrics.py              # Prometheus metrics
│   │       ├── pagerduty_client.py     # PagerDuty API wrapper
│   │       └── mcp.py                  # MCP client utilities
│   │
│   ├── api_server.py                   # FastAPI server entry point
│   ├── main.py                         # CLI agent entry point
│   ├── pyproject.toml                  # Python dependencies (uv)
│   ├── Dockerfile                      # Backend container
│   └── .env.example                    # Environment template
│
├── frontend/
│   ├── app/                            # Next.js App Router
│   │   ├── layout.tsx                  # Root layout
│   │   ├── (dashboard)/                # Protected routes
│   │   │   ├── layout.tsx              # Dashboard layout
│   │   │   ├── page.tsx                # Main dashboard
│   │   │   ├── incidents/
│   │   │   │   ├── page.tsx            # Incident list
│   │   │   │   └── [id]/
│   │   │   │       └── page.tsx        # Incident detail (7-tab analysis)
│   │   │   ├── ai-control/
│   │   │   │   └── page.tsx            # AI mode control panel
│   │   │   ├── settings/
│   │   │   │   ├── page.tsx            # General settings
│   │   │   │   └── integrations/
│   │   │   │       └── page.tsx        # Integration setup
│   │   │   ├── integrations/
│   │   │   │   └── kubernetes/
│   │   │   │       ├── page.tsx        # K8s dashboard
│   │   │   │       └── setup/
│   │   │   │           └── page.tsx    # K8s setup wizard
│   │   │   ├── test-alerts/
│   │   │   │   └── page.tsx            # Test alert sender
│   │   │   ├── monitoring/
│   │   │   │   └── page.tsx            # Monitoring dashboard
│   │   │   ├── analytics/
│   │   │   │   └── page.tsx            # Efficiency analytics
│   │   │   ├── security/
│   │   │   │   └── page.tsx            # Security settings
│   │   │   └── pricing/
│   │   │       └── page.tsx            # Subscription management
│   │   ├── api/                        # Next.js API routes
│   │   │   ├── v1/api-keys/            # API key management
│   │   │   ├── dashboard/              # Dashboard data
│   │   │   └── user/route.ts           # User info
│   │   └── payment/
│   │       └── redirect/page.tsx       # Payment callback
│   │
│   ├── components/
│   │   ├── ui/                         # Base UI components (shadcn/Radix)
│   │   │   ├── button.tsx
│   │   │   ├── card.tsx
│   │   │   ├── dialog.tsx
│   │   │   ├── select.tsx
│   │   │   ├── tabs.tsx
│   │   │   ├── badge.tsx
│   │   │   ├── input.tsx
│   │   │   ├── textarea.tsx
│   │   │   ├── switch.tsx
│   │   │   ├── slider.tsx
│   │   │   └── ... (~30+ components)
│   │   │
│   │   ├── dashboard/                  # Dashboard-specific components
│   │   │   ├── dashboard-layout.tsx
│   │   │   ├── incident-list.tsx
│   │   │   ├── ai-status-card.tsx
│   │   │   ├── alert-usage-card.tsx
│   │   │   └── ... (~15+ components)
│   │   │
│   │   ├── incidents/                  # Incident components
│   │   │   ├── incident-detail.tsx
│   │   │   ├── incident-header.tsx
│   │   │   ├── analysis-tabs.tsx       # 7-tab analysis view
│   │   │   ├── action-log.tsx
│   │   │   ├── report-export.tsx
│   │   │   └── ... (~10+ components)
│   │   │
│   │   ├── integrations/               # Integration setup
│   │   │   ├── kubernetes-setup.tsx
│   │   │   ├── pagerduty-setup.tsx
│   │   │   └── integration-status.tsx
│   │   │
│   │   ├── settings/                   # Settings components
│   │   │   ├── agent-settings.tsx
│   │   │   └── api-keys-manager.tsx
│   │   │
│   │   └── onboarding/                 # Setup wizard
│   │       ├── onboarding-flow.tsx
│   │       └── steps/
│   │           ├── step-pagerduty.tsx
│   │           ├── step-kubernetes.tsx
│   │           └── step-ai-mode.tsx
│   │
│   ├── lib/
│   │   ├── api-client.ts               # Typed API client
│   │   ├── types.ts                    # TypeScript type definitions
│   │   ├── utils.ts                    # Utility functions
│   │   ├── websocket.ts                # WebSocket client
│   │   ├── db/
│   │   │   ├── schema.ts              # Drizzle ORM schema
│   │   │   ├── queries.ts             # Query helpers
│   │   │   ├── dashboard-queries.ts   # Dashboard-specific queries
│   │   │   └── migrations/            # Database migrations
│   │   ├── hooks/
│   │   │   ├── use-agent-logs.ts      # SSE log streaming hook
│   │   │   ├── use-incidents.ts       # Incident fetching hook
│   │   │   ├── use-api.ts             # Generic API hook
│   │   │   └── ... (~15+ hooks)
│   │   ├── auth/
│   │   │   ├── middleware.ts          # Auth middleware
│   │   │   └── dependencies.ts        # Auth utilities
│   │   └── demo/
│   │       └── demo-incidents.ts      # Sample demo data
│   │
│   ├── package.json                    # Frontend dependencies
│   ├── next.config.ts                  # Next.js configuration
│   ├── tailwind.config.ts              # TailwindCSS config
│   ├── tsconfig.json                   # TypeScript config
│   ├── drizzle.config.ts              # Drizzle ORM config
│   └── Dockerfile                      # Frontend container
│
├── monitoring/                         # Monitoring stack
│   ├── prometheus/
│   │   ├── prometheus.yml              # Prometheus config
│   │   └── rules/
│   │       └── alert_rules.yml         # Alert rules
│   ├── grafana/
│   │   ├── provisioning/
│   │   │   ├── datasources/
│   │   │   │   └── prometheus.yml      # Auto-configure Prometheus
│   │   │   └── dashboards/
│   │   │       ├── dashboard.yml       # Dashboard provisioning
│   │   │       └── autoresolve.json    # Pre-built dashboard
│   │   └── grafana.ini                 # Grafana configuration
│   └── alertmanager/
│       └── alertmanager.yml            # Alert routing config
│
├── k8s/                                # Kubernetes manifests
│   ├── backend-deployment.yaml
│   ├── frontend-deployment.yaml
│   ├── postgres-deployment.yaml
│   ├── service.yaml
│   └── ingress.yaml
│
├── scripts/                            # Utility scripts
│   ├── deploy.sh                       # Production deployment
│   ├── setup-dev.sh                    # Development setup
│   ├── run-tests.sh                    # Test runner
│   └── chaos-test.sh                   # Chaos engineering tests
│
├── tests/                              # Test suites
│   ├── backend/
│   │   ├── test_webhooks.py            # Webhook handler tests
│   │   ├── test_agent.py               # AI agent tests
│   │   ├── test_mcp.py                 # MCP integration tests
│   │   └── test_services.py            # Service layer tests
│   └── frontend/
│       ├── test_dashboard.ts           # Dashboard component tests
│       └── test_incidents.ts           # Incident flow tests
│
├── docs/                               # Documentation
│   ├── architecture.md                 # Architecture overview
│   ├── api-reference.md                # API documentation
│   ├── deployment-guide.md             # Deployment instructions
│   └── mcp-integrations.md             # MCP setup guide
│
├── docker-compose.yml                  # Full stack (backend + frontend + DB)
├── docker-compose.monitoring.yml       # Monitoring stack (Prometheus + Grafana)
├── nginx.conf                          # Reverse proxy configuration
├── .env.example                        # Environment template
├── README.md                           # Project documentation
└── .gitignore
```
