# Observe AI

AI tooling for the two ends of a production incident: catching observability gaps **before** code ships, and investigating and fixing failures **after** it does.

| Component | What it does | Stack |
|---|---|---|
| [**AutoResolve**](AutoResolve/) | Receives incident alerts, investigates the Kubernetes cluster and Prometheus, asks Gemini for a root cause, and either recommends a fix or (in YOLO mode) applies it. Ships with a React dashboard and an MCP server. | Python 3.12, FastAPI, PostgreSQL, Kubernetes client, React + Vite |
| [**ObservaAI**](observaai/) | GitHub Action that reviews pull requests for missing metrics, logs and alerts, and creates Grafana dashboards and alert rules from PR comments such as `/observaai bundle create`. | Python 3.11+, GitHub API, Grafana API |
| [**Review agent**](pr-review-rag-agent/) | Retrieval-augmented code reviewer: indexes the repository into a FAISS vector index and posts context-aware review comments on pull requests. | Python 3.12, FAISS, Gemini embeddings |

All three use **Google Gemini** (`gemini-3.5-flash-lite` by default). Both AutoResolve and ObservaAI also expose their capabilities as **MCP tools**, so assistants such as Claude Code or Cursor can query incidents, the cluster and PR analysis directly.

## How it fits together

```mermaid
flowchart LR
  subgraph Before merge
    PR[Pull request] --> OA[ObservaAI<br/>observability review]
    PR --> RA[Review agent<br/>RAG code review]
    OA -- "/observaai bundle create" --> G[(Grafana<br/>dashboards + alerts)]
  end
  subgraph In production
    AL[Alert source<br/>Prometheus, Grafana, scripts] -- "POST /api/v1/incidents/" --> AR[AutoResolve API]
    AR --> K8S[(Kubernetes)]
    AR --> PROM[(Prometheus)]
    AR --> GEM[Gemini]
    AR --> SL[Slack]
    AR <--> UI[Dashboard]
  end
  MCP[MCP clients] -.-> AR
  MCP -.-> OA
```

## Quick start

**AutoResolve** (needs Docker, [kind](https://kind.sigs.k8s.io/), kubectl and Helm; full steps in [AutoResolve/README.md](AutoResolve/README.md)):

```bash
cd AutoResolve
cp .env.example .env          # set POSTGRES_PASSWORD and GEMINI_API_KEY
docker compose up -d
open http://localhost:3000    # dashboard
```

**ObservaAI** (from the repository root):

```bash
pip install -e '.[dev]'
export GITHUB_TOKEN=... GEMINI_API_KEY=...
# Generate dashboards and alerts for a PR and print the result (add --post-comment to reply on the PR)
python -m observaai --repo owner/repo --pr 123 --mode comment-command \
  --comment-body "/observaai bundle create"
# Review a PR for observability gaps and post the review on it
python -m observaai --repo owner/repo --pr 123
```

**Review agent**:

```bash
cd pr-review-rag-agent
pip install -e '.[dev]'
review-agent --repo-root .. index
review-agent --repo-root .. review --repo-owner O --repo-name R --pr-number N
```

## Repository layout

```
AutoResolve/
  core_api/          FastAPI service, agent logic, MCP server, tests
  dashboard/         React + Vite dashboard (served by nginx on :3000)
  docker-compose.yml Postgres, API, dashboard, Grafana
  simulate_incidents.sh  Creates real failing workloads in kind and reports them
observaai/           ObservaAI package (CLI, Grafana provisioning, MCP server, demo stack)
pr-review-rag-agent/ Review agent package
docs/                Architecture and design notes
.github/workflows/   CI plus the ObservaAI and review-agent PR workflows
```

## Documentation

- [Architecture](docs/architecture.md): components, data flow and deployment
- [AutoResolve agent](docs/autoresolve-agent.md): investigation strategies, YOLO mode and safety controls
- [API reference](docs/api.md): the incident webhook and the endpoints the dashboard uses
- [MCP servers](docs/mcp.md): tools exposed to AI assistants and how to connect them
- [ObservaAI](observaai/ci/README.md) and its [MCP server](observaai/mcp_server/README.md)
- [Review agent](pr-review-rag-agent/README.md)
- [Development](docs/development.md): running tests, CI and conventions

## Tests and CI

Every push and pull request runs [`ci.yml`](.github/workflows/ci.yml):

| Job | Checks |
|---|---|
| ObservaAI | ruff, ruff format, mypy, unit tests |
| Review agent | ruff, ruff format, strict mypy, pytest |
| AutoResolve API | dependency lock, lint, import check, MCP server contract tests |
| AutoResolve dashboard | oxlint, TypeScript, Vitest, production build |

AutoResolve also has a black-box suite (`core_api/tests/blackbox`) that drives the running API over HTTP; it needs the Docker stack, so it runs locally rather than in CI. See [docs/development.md](docs/development.md).
