# ObservaAI PR Analysis

The code lives in the `observaai` package at the repository root (`python -m observaai`, or the `observaai` console script). `observaai/ci/pr_analysis.py` is kept as a thin entry point for existing workflows.

This workflow analyzes PR diffs for observability gaps and posts PR review comments.

It also supports PR comment commands:
- `/create dashboard`
- `/create alert`
- `/observaai plan`
- `/observaai dashboard create`
- `/observaai dashboard create demo`
- `/observaai alert create`
- `/observaai bundle create`

## Required Secrets
- `GEMINI_API_KEY`
- `GITHUB_TOKEN` (provided automatically by GitHub Actions)
- `GRAFANA_TOKEN` (required for real dashboard/alert creation)

## Optional Variables
- `GEMINI_API_BASE` (default: `https://generativelanguage.googleapis.com/v1beta`)
- `GEMINI_MODEL` (default: `gemini-3.5-flash-lite`)
- `GRAFANA_URL` (for example `https://your-stack.grafana.net`)
- `GRAFANA_DATASOURCE_UID` (optional, auto-discovered if omitted)
- `OBSERVAAI_MODE` (`auto`, `real`, `artifact`, `demo`; default: `auto`)
- `OBSERVAAI_DEMO_GRAFANA_URL` (used when `OBSERVAAI_MODE=demo`)
- `OBSERVAAI_DEMO_GRAFANA_TOKEN` (used when `OBSERVAAI_MODE=demo`)
- `OBSERVAAI_DEMO_GRAFANA_DATASOURCE_UID` (used when `OBSERVAAI_MODE=demo`)
- `OBSERVAAI_ARTIFACT_DATASOURCE_UID` (default: `prometheus`)
- `OBSERVAAI_ARTIFACT_DATASOURCE_NAME` (default: `Prometheus`)
- `OBSERVA_SERVICE_NAME`
- `OBSERVA_DEFAULT_METRIC_PREFIX` (default: `service`)
- `OBSERVA_TEAM_TAGS`
- `OBSERVA_MAX_INLINE_COMMENTS` (default: `10`)

## Modes

### Real Mode
If `GRAFANA_URL` and `GRAFANA_TOKEN` are present, ObservaAI creates real Grafana dashboards and alert rules from PR comments.

### Artifact Mode
If Grafana credentials are missing, ObservaAI now writes Grafana-shaped JSON payloads to:

- `.observaai/artifacts/pr-<n>/dashboard.json`
- `.observaai/artifacts/pr-<n>/alerts.json`
- `.observaai/artifacts/pr-<n>/metadata.json`

The comment response includes the output mode, datasource assumption, metric prefix, and artifact file paths.

### Demo Mode
Set `OBSERVAAI_MODE=demo` to prefer local demo Grafana settings. Demo mode now supports either a bearer token or local basic auth credentials. By default it assumes:

- `OBSERVAAI_DEMO_GRAFANA_URL=http://localhost:3002`
- `OBSERVAAI_DEMO_GRAFANA_USER=admin`
- `OBSERVAAI_DEMO_GRAFANA_PASSWORD=admin`
- `OBSERVAAI_DEMO_GRAFANA_DATASOURCE_UID=prometheus`

If the local demo Grafana is not configured or provisioning fails, ObservaAI falls back to artifact mode instead of failing.

## Local Demo Stack

Start the local Grafana + Prometheus + fake-metrics stack:

```bash
chmod +x observaai/demo/start-demo.sh observaai/demo/stop-demo.sh
./observaai/demo/start-demo.sh
```

This starts:

- Grafana at `http://localhost:3002`
- Prometheus at `http://localhost:9091`
- a fake metrics app at `http://localhost:18080/metrics`

Then provision a demo dashboard directly into local Grafana:

```bash
export OBSERVAAI_MODE=demo
export OBSERVA_SERVICE_NAME=observaai-demo
export OBSERVA_DEFAULT_METRIC_PREFIX=service

python -m observaai \
  --repo owner/repo \
  --pr 123 \
  --mode comment-command \
  --comment-body "/observaai dashboard create demo"
```

The CLI response should include a local Grafana dashboard URL. Open that link and you should see live dummy data from the demo Prometheus target.

## CLI Usage

You can run the same comment-command path locally without a GitHub issue comment event. Install the package once with `pip install -e '.[dev]'` from the repository root, then:

```bash
python -m observaai \
  --repo owner/repo \
  --pr 123 \
  --mode comment-command \
  --comment-body "/observaai bundle create"
```

Add `--post-comment` if you want the CLI run to also publish the generated response back to the PR.
