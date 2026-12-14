# Architecture

Observe AI is three independent tools that share one language model (Gemini) and one goal: fewer and shorter production incidents.

```mermaid
flowchart TB
  subgraph GitHub
    PR[Pull request] --> W1[observaai-pr.yml]
    PR --> W2[pr-review-rag-agent.yml]
    C["PR comment<br/>/observaai ..."] --> W3[observaai-comment-trigger.yml]
  end
  W1 & W3 --> OA[ObservaAI]
  W2 --> RA[Review agent]
  OA --> GF[(Grafana)]
  OA & RA --> GEM[Gemini]
  RA --> FAISS[(FAISS index<br/>cached between runs)]

  subgraph Runtime
    SRC[Alert sources] --> AR[AutoResolve API]
    AR --> PG[(PostgreSQL)]
    AR --> K8S[(Kubernetes)]
    AR --> PROM[(Prometheus)]
    AR --> GEM
    AR --> SLACK[Slack]
    UI[Dashboard] <--> AR
  end

  MCPC[MCP clients] -.-> MCP1[AutoResolve MCP server] -.-> AR & K8S & PROM
  MCPC -.-> MCP2[ObservaAI MCP server] -.-> OA & RA
```

## AutoResolve

| Part | Technology | Responsibility |
|---|---|---|
| `core_api` | FastAPI, asyncpg, Kubernetes Python client, google-genai | Incident store, the investigation agent, agent controls, SSE log stream, integration checks |
| `dashboard` | React 19, Vite, TanStack Query, React Router; served by nginx | Operator UI. nginx proxies `/api` to `core_api`, so there is one origin and no CORS in production |
| PostgreSQL 16 | | `incidents` (timeline as JSONB), `incident_analysis`, `incident_reports`, `agent_settings`; created on startup |
| Grafana | | Dashboards; linked from reports |

Data flow for one incident:

1. An alert source (Grafana or Alertmanager webhook, a script, the dashboard) calls `POST /api/v1/incidents/`.
2. The incident is stored and returned at once. The investigation runs as a background task: see [autoresolve-agent.md](autoresolve-agent.md).
3. Progress is streamed over SSE. The dashboard polls the incident and analysis every few seconds while the analysis is pending.
4. The finished analysis is stored in `incident_analysis`. Every action (agent or human) is appended to the incident timeline.

### Deployment

`AutoResolve/docker-compose.yml` runs PostgreSQL, the API, the dashboard and Grafana on a private network, with all ports bound to `127.0.0.1`. The API container also joins the `kind` Docker network so it can reach a local [kind](https://kind.sigs.k8s.io/) cluster by container name, using a kubeconfig generated with `kind get kubeconfig --internal` (TLS verification stays on). Prometheus runs inside the cluster (`kube-prometheus-stack`) and is reached through a NodePort.

For another cluster, mount a kubeconfig for it and set `K8S_CONTEXT` and `PROMETHEUS_URL`. `core_api/Dockerfile.prod` builds an image without hot reload that runs as a non-root user.

### Security notes

- No authentication is built in; the stack is meant to run on localhost or behind an authenticating proxy. Operator names on the timeline are self-declared.
- CORS is restricted to `CORS_ORIGINS`; the dashboard does not need CORS because nginx serves it and the API from one origin.
- The dashboard sets a strict Content Security Policy and other security headers.
- Cluster changes are gated twice (server environment ceiling and YOLO mode or operator confirmation). See the safety model in [autoresolve-agent.md](autoresolve-agent.md#safety-model).
- Secrets live in `.env` files, which are gitignored. The kubeconfig is gitignored and should be `chmod 600`.

## ObservaAI

A Python package (`observaai/`) run by GitHub Actions on pull requests:

1. Fetch the PR diff (GitHub API, falling back to `gh pr diff`).
2. Find observability gaps with keyword heuristics (new endpoints without metrics, error paths without logging, and so on).
3. Ask Gemini for dashboards and alert rules that fit the change, then merge them with the heuristic suggestions. Without Gemini, the heuristic suggestions are used alone.
4. Post a review with inline comments.

PR comments like `/observaai bundle create` generate Grafana dashboards and alert rules in one of three modes: `real` (Grafana API), `demo` (the local demo Grafana) or `artifact` (Grafana-shaped JSON written to `.observaai/artifacts/`). Any provisioning failure falls back to `artifact`. Fork PRs skip AI analysis so secrets are never exposed. Details: [observaai/ci/README.md](../observaai/ci/README.md).

## Review agent

A separately packaged tool (`pr-review-rag-agent/`) that chunks the repository, embeds the chunks with Gemini embeddings into a FAISS index (unchanged chunks reuse their vectors), retrieves the code most relevant to each changed hunk, and asks Gemini for review comments with that context. Details: [pr-review-rag-agent/README.md](../pr-review-rag-agent/README.md).
