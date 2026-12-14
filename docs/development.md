# Development

Each component is developed and tested on its own. CI runs everything in [`.github/workflows/ci.yml`](../.github/workflows/ci.yml).

## ObservaAI (repository root, Python 3.11+)

```bash
pip install -e '.[dev]'
ruff check . && ruff format --check . && mypy
pytest                     # or: python -m unittest discover -s observaai/tests -p 'test_*.py'
```

Local Grafana and Prometheus with fake metrics, for trying `/observaai ... demo` commands:

```bash
./observaai/demo/start-demo.sh    # Grafana :3002 (admin/admin), Prometheus :9091, metrics app :18080
./observaai/demo/stop-demo.sh
```

Environment variables are listed in [observaai/ci/README.md](../observaai/ci/README.md); a template is in [`.env.example`](../.env.example).

## Review agent (`pr-review-rag-agent/`, Python 3.12+)

```bash
cd pr-review-rag-agent
pip install -e '.[dev]'
ruff check . && ruff format --check . && mypy && pytest -q
```

## AutoResolve API (`AutoResolve/core_api/`, Python 3.12, [uv](https://docs.astral.sh/uv/))

```bash
cd AutoResolve/core_api
uv sync
uvx ruff check --select F,E9 src api_server.py mcp_server.py
uv run --with pytest pytest tests/test_mcp_server.py -q          # no services needed
uv run --with pytest --with httpx pytest tests/blackbox -q       # needs the running stack
```

The Docker stack (`docker compose up -d` in `AutoResolve/`) mounts `core_api/` into the container and reloads on change, so the black-box tests can run against your edits directly. The tests create low-severity incidents and delete them when done; set `AUTORESOLVE_API_URL` to test another instance.

## AutoResolve dashboard (`AutoResolve/dashboard/`, Node 22)

```bash
cd AutoResolve/dashboard
npm install
npm run dev          # http://localhost:5173, proxies /api to localhost:8000
npm run lint && npm run typecheck && npm test && npm run build
```

Conventions: colours, spacing and type come from CSS variables in `src/styles/tokens.css`; components use those names rather than raw values. Server state goes through TanStack Query hooks in `src/api/hooks.ts`. Severity and status are always shown with a text label, never colour alone.

After changing the dashboard, rebuild its container with `docker compose up -d --build dashboard`.

## Workflows

| Workflow | Trigger | Does |
|---|---|---|
| `ci.yml` | push, pull request | Lint, type-check, test and build all four components |
| `observaai-pr.yml` | pull request | ObservaAI observability review |
| `observaai-comment-trigger.yml` | PR comment from an owner, member or collaborator | Runs `/observaai ...` and `/create ...` commands (dashboards and alerts); other comments are ignored |
| `pr-review-rag-agent.yml` | pull request | RAG code review |

Repository secrets: `GEMINI_API_KEY`, plus `GRAFANA_TOKEN` for real Grafana provisioning. Optional repository variables: `GRAFANA_URL` and `GRAFANA_DATASOURCE_UID`; `OBSERVA_SERVICE_NAME`, `OBSERVA_DEFAULT_METRIC_PREFIX`, `OBSERVA_TEAM_TAGS`, `OBSERVA_MAX_INLINE_COMMENTS`; and model overrides (`GEMINI_API_BASE`, `GEMINI_MODEL`, `GEMINI_CHAT_MODEL`, `GEMINI_EMBEDDING_MODEL`). Unset or empty values fall back to the defaults. In Actions, ObservaAI provisions real Grafana resources when `GRAFANA_URL` and `GRAFANA_TOKEN` are set, and writes artifact JSON otherwise. Fork PRs skip AI analysis so secrets are not exposed. Dependabot keeps actions, pip, uv and npm dependencies up to date weekly.
