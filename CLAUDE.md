# CLAUDE.md

Guidance for AI coding assistants working in this repository.

## What is here

Three independent products that share Gemini as their model (`gemini-3.5-flash-lite` by default):

- `AutoResolve/`: AI on-call agent for Kubernetes.
  - `core_api/`: FastAPI and PostgreSQL. The agent logic lives in `src/endpoints/routers/incidents.py`.
  - `dashboard/`: React + Vite, served by nginx.
  - `core_api/mcp_server.py`: MCP server built on the official SDK.
- `observaai/`: PR observability reviewer and Grafana provisioner, packaged at the repo root (`pyproject.toml`). `observaai/ci/pr_analysis.py` is only a compatibility entry point that re-exports the package.
- `pr-review-rag-agent/`: RAG code-review bot, packaged separately (`src/` layout).
- `observaai/mcp_server/`: a custom line-delimited JSON-RPC server wrapping ObservaAI and the review agent. Logic stays in the products; `adapters/` only translate.

Docs: `README.md`, `AutoResolve/README.md`, `docs/` (architecture, agent, API, MCP, development).

## Commands

```bash
# ObservaAI (root)
pip install -e '.[dev]' && ruff check . && ruff format --check . && mypy && pytest

# Review agent
cd pr-review-rag-agent && pip install -e '.[dev]' && ruff check . && ruff format --check . && mypy && pytest -q

# AutoResolve stack (needs kind cluster + kubeconfig.internal.yaml; see AutoResolve/README.md)
cd AutoResolve && docker compose up -d                 # API :8000, dashboard :3000, Grafana :3001

# AutoResolve API tests (from AutoResolve/core_api)
uv run --with pytest pytest tests/test_mcp_server.py -q
uv run --with pytest --with httpx pytest tests/blackbox -q   # against the running stack

# Dashboard (from AutoResolve/dashboard)
npm run lint && npm run typecheck && npm test && npm run build
```

The compose stack mounts `core_api/` into the container and reloads on change. Dashboard changes need `docker compose up -d --build dashboard`.

## Rules that matter

- **Cluster safety.** Every tool that changes the cluster checks `K8S_ENABLE_DESTRUCTIVE_OPERATIONS`. The agent only fixes things automatically when YOLO mode (agent mode `elite`, stored in `agent_settings`) is on, and it is off by default. Keep both gates on any new remediation. Remediation results must never be simulated: a failed fix is reported as failed. Only read-only tools may fall back to simulated data, and they must set `source: "simulated"`.
- **Honest analysis.** Analyses record `analysis_source` (`gemini` or `rule_based_fallback`) and the error. Keep that when changing the analysis path.
- **Demo data.** The analytics, monitoring, security and settings routers return sample data. `DemoDataMiddleware` adds `X-Data-Source: demo`. Do not present their output as real.
- **ObservaAI degrades gracefully.** Any Grafana provisioning failure falls back to the artifact bundle. Fork PRs skip AI analysis.
- **MCP.** AutoResolve MCP cluster changes require `MCP_ALLOW_CLUSTER_CHANGES=true`. Tool names must stay unique across both servers. To add an ObservaAI MCP tool, add a request dataclass in `schemas.py`, register it in `tools.py`, and put the logic in an adapter. Tests patch at the adapter module path.
- **Secrets.** `.env` files and `kubeconfig*` are gitignored. Never read, print or commit them.
- **Dashboard style.** Use tokens from `src/styles/tokens.css` rather than raw colours. Keep severity and status as text plus colour. Use Phosphor icons, not emoji.
- **Black-box tests.** API tests go in `core_api/tests/blackbox` and talk HTTP only. Create low-severity incidents through the `make_incident` fixture, which cleans up after itself.
