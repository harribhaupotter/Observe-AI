#!/usr/bin/env python3
import argparse
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Dict, List, Tuple

import requests

GITHUB_API = "https://api.github.com"
DEFAULT_GEMINI_MODEL = "gemini-2.5-flash"
DEFAULT_METRIC_PREFIX = "service"
DEFAULT_REFRESH = "30s"
DEFAULT_ARTIFACT_DATASOURCE_UID = "prometheus"
DEFAULT_ARTIFACT_DATASOURCE_NAME = "Prometheus"
DEFAULT_ARTIFACT_DATASOURCE_TYPE = "prometheus"
ARTIFACT_DIRNAME = ".observaai/artifacts"
VALID_OBSERVAAI_MODES = {"auto", "real", "artifact", "demo"}

LOG_KEYWORDS = ["log.", "logger", "slog", "zap", "console.", "print(", "logging."]
METRIC_KEYWORDS = ["metric", "prometheus", "statsd", "datadog", "otel", "histogram", "counter", "gauge"]
TRACE_KEYWORDS = ["trace", "span", "opentelemetry", "otel"]
RISK_KEYWORDS = [
    "http", "route", "handler", "endpoint", "grpc", "kafka", "queue", "job", "cron",
    "requests", "axios", "fetch", "db.", "sql", "redis", "s3", "gcs", "pubsub"
]
ERROR_KEYWORDS = ["error", "err", "exception", "throw", "raise", "panic", "catch", "except"]


@dataclass
class ProvisioningResult:
    mode: str
    requested_mode: str = ""
    datasource: dict = field(default_factory=dict)
    folder_title: str = ""
    folder_uid: str = ""
    created_dashboards: List[dict] = field(default_factory=list)
    created_alerts: List[dict] = field(default_factory=list)
    artifact_paths: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    provisioning_error: str = ""


@dataclass
class GrafanaConnection:
    url: str
    token: str = ""
    preferred_uid: str = ""
    username: str = ""
    password: str = ""

    @property
    def basic_auth(self) -> tuple[str, str] | None:
        if self.username and self.password:
            return (self.username, self.password)
        return None

    @property
    def is_configured(self) -> bool:
        return bool(self.url and (self.token or self.basic_auth))


def load_event(path: str) -> dict:
    if not path or not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def read_int_env(name: str, default: int) -> int:
    raw_value = os.environ.get(name)
    if raw_value is None:
        return default

    value = raw_value.strip()
    if not value:
        return default

    try:
        return int(value)
    except ValueError:
        print(
            f"Invalid integer for {name}: {raw_value!r}. Falling back to {default}.",
            file=sys.stderr,
        )
        return default


def clamp_int(value, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, parsed))


def to_relative_path(path: Path) -> str:
    try:
        return str(path.relative_to(Path.cwd()))
    except ValueError:
        return str(path)


def resolve_observaai_mode(requested_mode: str = "") -> str:
    env_mode = os.environ.get("OBSERVAAI_MODE", "auto").strip().lower() or "auto"
    if env_mode not in VALID_OBSERVAAI_MODES:
        env_mode = "auto"

    command_mode = (requested_mode or "").strip().lower()
    if command_mode in VALID_OBSERVAAI_MODES:
        return command_mode
    return env_mode


def build_assumed_datasource(mode: str, preferred_uid: str = "") -> dict:
    uid = preferred_uid or os.environ.get("OBSERVAAI_ARTIFACT_DATASOURCE_UID", "").strip() or DEFAULT_ARTIFACT_DATASOURCE_UID
    datasource_type = os.environ.get("OBSERVAAI_ARTIFACT_DATASOURCE_TYPE", "").strip() or DEFAULT_ARTIFACT_DATASOURCE_TYPE
    default_name = "Demo Prometheus" if mode == "demo" else DEFAULT_ARTIFACT_DATASOURCE_NAME
    name = os.environ.get("OBSERVAAI_ARTIFACT_DATASOURCE_NAME", "").strip() or default_name
    return {
        "uid": uid,
        "type": datasource_type,
        "name": name,
    }


def resolve_grafana_connection(mode: str) -> GrafanaConnection:
    if mode == "demo":
        return GrafanaConnection(
            url=(
                os.environ.get("OBSERVAAI_DEMO_GRAFANA_URL", "").strip()
                or os.environ.get("GRAFANA_URL", "").strip()
                or "http://localhost:3001"
            ),
            token=os.environ.get("OBSERVAAI_DEMO_GRAFANA_TOKEN", "").strip(),
            preferred_uid=(
                os.environ.get("OBSERVAAI_DEMO_GRAFANA_DATASOURCE_UID", "").strip()
                or os.environ.get("GRAFANA_DATASOURCE_UID", "").strip()
                or DEFAULT_ARTIFACT_DATASOURCE_UID
            ),
            username=os.environ.get("OBSERVAAI_DEMO_GRAFANA_USER", "").strip() or "admin",
            password=os.environ.get("OBSERVAAI_DEMO_GRAFANA_PASSWORD", "").strip() or "admin",
        )

    return GrafanaConnection(
        url=os.environ.get("GRAFANA_URL", "").strip(),
        token=os.environ.get("GRAFANA_TOKEN", "").strip(),
        preferred_uid=os.environ.get("GRAFANA_DATASOURCE_UID", "").strip(),
        username=os.environ.get("GRAFANA_BASIC_AUTH_USER", "").strip(),
        password=os.environ.get("GRAFANA_BASIC_AUTH_PASSWORD", "").strip(),
    )


def build_threshold_steps(thresholds: List[dict]) -> dict:
    steps = [{"color": "green", "value": None}]
    for item in thresholds:
        if not isinstance(item, dict):
            continue
        value = item.get("value")
        try:
            numeric_value = float(value)
        except (TypeError, ValueError):
            continue
        steps.append(
            {
                "color": str(item.get("color", "red")),
                "value": numeric_value,
            }
        )
    return {"mode": "absolute", "steps": steps}


def build_artifact_directory(pr_number: int) -> Path:
    return Path.cwd() / ARTIFACT_DIRNAME / f"pr-{pr_number}"


def write_json_artifact(path: Path, payload) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return to_relative_path(path)


def gh_request(method: str, url: str, token: str, headers: dict = None, **kwargs):
    h = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        h["Authorization"] = f"token {token}"
    if headers:
        h.update(headers)
    resp = requests.request(method, url, headers=h, **kwargs)
    return resp


def fetch_pr_diff_with_gh(repo: str, pr_number: int) -> str:
    if not shutil.which("gh"):
        raise RuntimeError("GitHub CLI is not installed")

    result = subprocess.run(
        ["gh", "pr", "diff", str(pr_number), "--repo", repo],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        raise RuntimeError(f"`gh pr diff` failed: {stderr or f'exit {result.returncode}'}")
    if not result.stdout.strip():
        raise RuntimeError("`gh pr diff` returned an empty diff")
    return result.stdout


def fetch_pr_diff(repo: str, pr_number: int, token: str) -> str:
    url = f"{GITHUB_API}/repos/{repo}/pulls/{pr_number}"
    api_error = ""
    try:
        resp = gh_request("GET", url, token, headers={"Accept": "application/vnd.github.v3.diff"})
        if resp.status_code < 300:
            return resp.text
        api_error = f"Failed to fetch diff: {resp.status_code} {resp.text}"
    except requests.RequestException as exc:
        api_error = f"Failed to fetch diff: {exc}"

    try:
        return fetch_pr_diff_with_gh(repo, pr_number)
    except Exception as gh_exc:
        if api_error:
            raise RuntimeError(f"{api_error}; fallback via gh failed: {gh_exc}") from gh_exc
        raise


def fetch_pr_metadata(repo: str, pr_number: int, token: str) -> dict:
    url = f"{GITHUB_API}/repos/{repo}/pulls/{pr_number}"
    response = gh_request("GET", url, token)
    if response.status_code >= 300:
        raise RuntimeError(f"Failed to fetch PR metadata: {response.status_code} {response.text}")
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected PR metadata payload")
    return payload


def parse_diff(diff_text: str) -> Dict[str, dict]:
    files: Dict[str, dict] = {}
    current_file = None
    new_line = 0
    in_hunk = False

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            current_file = None
            in_hunk = False
            continue
        if line.startswith("+++ b/"):
            current_file = line[6:]
            if current_file not in files:
                files[current_file] = {
                    "added_lines": [],
                    "added_line_numbers": set(),
                }
            continue
        if line.startswith("@@ "):
            in_hunk = True
            # @@ -a,b +c,d @@
            m = re.search(r"\+([0-9]+)(?:,([0-9]+))?", line)
            if m:
                new_line = int(m.group(1))
            else:
                new_line = 0
            continue
        if not in_hunk or current_file is None:
            continue

        if line.startswith("+") and not line.startswith("+++ "):
            content = line[1:]
            files[current_file]["added_lines"].append((new_line, content))
            files[current_file]["added_line_numbers"].add(new_line)
            new_line += 1
        elif line.startswith("-") and not line.startswith("--- "):
            # removed line, do not advance new_line
            continue
        else:
            new_line += 1

    return files


def contains_any(text: str, keywords: List[str]) -> bool:
    t = text.lower()
    return any(k in t for k in keywords)


def heuristic_gaps(files: Dict[str, dict]) -> List[dict]:
    gaps = []

    for path, info in files.items():
        added = info["added_lines"]
        if not added:
            continue

        added_text = "\n".join([t for _, t in added]).lower()
        has_logs = contains_any(added_text, LOG_KEYWORDS)
        has_metrics = contains_any(added_text, METRIC_KEYWORDS)
        has_traces = contains_any(added_text, TRACE_KEYWORDS)
        has_risky = contains_any(added_text, RISK_KEYWORDS)

        # Metric gap for risky code paths
        if has_risky and not has_metrics:
            line_num = added[0][0]
            gaps.append({
                "file": path,
                "line": line_num,
                "type": "metric",
                "message": "Potential missing metrics for new operational behavior.",
                "suggestion": "Add counters and latency histograms for this code path.",
            })

        # Trace gap for external calls
        if has_risky and not has_traces:
            line_num = added[0][0]
            gaps.append({
                "file": path,
                "line": line_num,
                "type": "trace",
                "message": "Potential missing trace spans for new external interaction.",
                "suggestion": "Wrap external calls with tracing spans (OpenTelemetry).",
            })

        # Log gap around error handling
        for i, (line_num, text) in enumerate(added):
            if contains_any(text, ERROR_KEYWORDS):
                window = "\n".join([t for _, t in added[max(i - 3, 0): i + 4]]).lower()
                if not contains_any(window, LOG_KEYWORDS):
                    gaps.append({
                        "file": path,
                        "line": line_num,
                        "type": "log",
                        "message": "Error handling added without nearby structured logging.",
                        "suggestion": "Log the error with context before returning/raising.",
                    })
                    break

    return gaps


def detect_comment_commands(comment_body: str) -> dict:
    normalized = " ".join(comment_body.lower().split())
    wants_dashboards = "/create dashboard" in normalized or "/create dashboards" in normalized
    wants_alerts = "/create alert" in normalized or "/create alerts" in normalized
    wants_dashboards = wants_dashboards or "/observaai dashboard create" in normalized
    wants_alerts = wants_alerts or "/observaai alert create" in normalized
    wants_bundle = "/observaai bundle create" in normalized
    wants_plan = "/observaai plan" in normalized

    requested_mode = ""
    mode_match = re.search(
        r"/observaai\s+(?:dashboard|alert|bundle)\s+create\s+(artifact|demo|real)\b",
        normalized,
    )
    if mode_match:
        requested_mode = mode_match.group(1)

    return {
        "dashboards": wants_dashboards or wants_bundle,
        "alerts": wants_alerts or wants_bundle,
        "bundle": wants_bundle,
        "plan": wants_plan,
        "requested_mode": requested_mode,
    }


def slugify(value: str, max_length: int = 40) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    if not normalized:
        normalized = "observaai"
    return normalized[:max_length].rstrip("-")


def should_ignore_comment(event: dict) -> bool:
    comment = event.get("comment", {}) or {}
    user = comment.get("user", {}) or {}
    login = str(user.get("login", "")).lower()
    if login.endswith("[bot]"):
        return True
    body = str(comment.get("body", ""))
    commands = detect_comment_commands(body)
    return not (commands.get("dashboards") or commands.get("alerts") or commands.get("plan"))


def build_prompt(diff_snippet: str, service_name: str, metric_prefix: str, team_tags: str) -> str:
    return f"""
You are an observability expert. Analyze this PR diff for missing logs, metrics, and traces.
Return ONLY valid JSON with the schema below (no markdown, no commentary).

Schema:
{{
  \"gaps\": [{{\"file\":\"\",\"line\":0,\"type\":\"log|metric|trace\",\"message\":\"\",\"suggestion\":\"\"}}],
  \"dashboard_panels\": [
    {{
      \"title\":\"\",
      \"panel_type\":\"timeseries|stat|bargauge\",
      \"promql\":\"\",
      \"legend\":\"\",
      \"unit\":\"\",
      \"description\":\"\",
      \"width\":12,
      \"height\":8,
      \"thresholds\":[{{\"color\":\"red\",\"value\":1}}],
      \"refresh\":\"30s\"
    }}
  ],
  \"alert_rules\": [{{\"name\":\"\",\"expr\":\"\",\"for\":\"5m\",\"severity\":\"warning\",\"summary\":\"\"}}]
}}

Context:
- service_name: {service_name or 'unknown'}
- metric_prefix: {metric_prefix or DEFAULT_METRIC_PREFIX}
- team_tags: {team_tags or 'none'}

Requirements:
- Prefer Prometheus-compatible PromQL.
- Include request-rate, error-rate, and latency panels when the diff implies an HTTP service.
- Include business or queue/job panels if the diff suggests them.
- Set `unit`, `description`, and sensible `width` and `height`.
- Use concise, production-ready titles and alert summaries.

Diff:
{diff_snippet}
""".strip()


def extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("{") and text.endswith("}"):
        return json.loads(text)
    # Try to locate first JSON object
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        return json.loads(m.group(0))
    raise ValueError("No JSON object found")


def _generate_content(api_base: str, model: str, api_key: str, prompt: str) -> requests.Response:
    url = f"{api_base}/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [
            {"role": "user", "parts": [{"text": prompt}]}
        ],
        "generationConfig": {"temperature": 0.2},
    }
    return requests.post(url, json=payload, timeout=60)


def call_gemini(prompt: str, api_key: str, api_base: str, model: str) -> dict:
    if not api_key:
        return {}
    api_base = api_base or "https://generativelanguage.googleapis.com/v1beta"
    selected_model = model or DEFAULT_GEMINI_MODEL

    resp = _generate_content(api_base, selected_model, api_key, prompt)
    if resp.status_code == 404 and selected_model != DEFAULT_GEMINI_MODEL:
        print(
            f"Gemini model {selected_model!r} not found; retrying with {DEFAULT_GEMINI_MODEL!r}.",
            file=sys.stderr,
        )
        selected_model = DEFAULT_GEMINI_MODEL
        resp = _generate_content(api_base, selected_model, api_key, prompt)

    if resp.status_code >= 300:
        raise RuntimeError(f"Gemini API error for model {selected_model}: {resp.status_code} {resp.text}")

    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        return {}
    text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
    if not text:
        return {}
    return extract_json(text)


def merge_results(heuristic: List[dict], ai: dict) -> Tuple[List[dict], List[dict], List[dict]]:
    gaps = list(heuristic)
    if ai and isinstance(ai, dict):
        gaps.extend(ai.get("gaps", []) or [])
    dashboards = (ai or {}).get("dashboard_panels", []) or []
    alerts = (ai or {}).get("alert_rules", []) or []
    return gaps, dashboards, alerts


def fallback_suggestions(gaps: List[dict], metric_prefix: str) -> Tuple[List[dict], List[dict]]:
    if not gaps:
        return [], []
    prefix = metric_prefix or DEFAULT_METRIC_PREFIX
    dashboards = [
        {
            "title": "Request Rate",
            "panel_type": "timeseries",
            "promql": f"rate({prefix}_requests_total[5m])",
            "legend": "{{method}} {{route}}",
            "unit": "reqps",
            "description": "Requests per second across the changed service.",
            "width": 12,
            "height": 8,
            "refresh": DEFAULT_REFRESH,
        },
        {
            "title": "P95 Latency",
            "panel_type": "timeseries",
            "promql": f"histogram_quantile(0.95, sum(rate({prefix}_request_duration_seconds_bucket[5m])) by (le))",
            "legend": "p95",
            "unit": "s",
            "description": "P95 request latency based on Prometheus histogram buckets.",
            "width": 12,
            "height": 8,
            "thresholds": [
                {"color": "orange", "value": 0.5},
                {"color": "red", "value": 1.0},
            ],
            "refresh": DEFAULT_REFRESH,
        },
        {
            "title": "Error Rate",
            "panel_type": "timeseries",
            "promql": (
                f"sum(rate({prefix}_requests_total{{status=~\"5..\"}}[5m])) "
                f"/ clamp_min(sum(rate({prefix}_requests_total[5m])), 0.0001)"
            ),
            "legend": "5xx ratio",
            "unit": "percentunit",
            "description": "Ratio of 5xx responses to total requests.",
            "width": 12,
            "height": 8,
            "thresholds": [
                {"color": "orange", "value": 0.02},
                {"color": "red", "value": 0.05},
            ],
            "refresh": DEFAULT_REFRESH,
        },
    ]
    alerts = [
        {
            "name": "HighErrorRate",
            "expr": f"rate({prefix}_requests_total{{status=~\"5..\"}}[5m]) / rate({prefix}_requests_total[5m]) > 0.05",
            "for": "5m",
            "severity": "warning",
            "summary": "High 5xx error rate",
        },
        {
            "name": "HighLatencyP95",
            "expr": f"histogram_quantile(0.95, sum(rate({prefix}_request_duration_seconds_bucket[5m])) by (le)) > 1.0",
            "for": "5m",
            "severity": "warning",
            "summary": "P95 latency above 1s",
        },
    ]
    return dashboards, alerts


def build_review_summary(gaps: List[dict], dashboards: List[dict], alerts: List[dict]) -> str:
    lines = []
    lines.append("ObservaAI PR Analysis")
    lines.append("")
    lines.append(f"Gaps detected: {len(gaps)}")
    if gaps:
        for g in gaps[:10]:
            lines.append(f"- {g.get('type','gap')} gap: {g.get('message','').strip()} ({g.get('file')}:{g.get('line')})")
    lines.append("")
    if dashboards:
        lines.append("Suggested Grafana panels (examples):")
        for d in dashboards[:5]:
            title = d.get("title", "panel")
            promql = d.get("promql", "")
            lines.append(f"- {title}: `{promql}`")
        lines.append("")
    if alerts:
        lines.append("Suggested Prometheus alert rules (examples):")
        for a in alerts[:5]:
            name = a.get("name", "alert")
            expr = a.get("expr", "")
            lines.append(f"- {name}: `{expr}`")
        lines.append("")
    lines.append("Use `/observaai plan`, `/observaai dashboard create`, `/observaai alert create`, or `/observaai bundle create` in a PR comment to provision Grafana resources or generate artifact bundles.")
    return "\n".join(lines)


def build_command_response(
    pr_number: int,
    commands: dict[str, bool],
    dashboards: List[dict],
    alerts: List[dict],
    provisioning: ProvisioningResult,
    metric_prefix: str,
) -> str:
    lines = []
    lines.append("ObservaAI Command Response")
    lines.append("")
    lines.append(f"Generated from PR #{pr_number}.")
    lines.append("")
    if commands.get("plan"):
        lines.append("Command: plan")
    elif commands.get("bundle"):
        lines.append("Command: bundle create")
    elif commands.get("dashboards") and commands.get("alerts"):
        lines.append("Command: dashboard create + alert create")
    elif commands.get("dashboards"):
        lines.append("Command: dashboard create")
    elif commands.get("alerts"):
        lines.append("Command: alert create")
    lines.append(f"Output mode: {provisioning.mode}")
    lines.append(f"Metric prefix: `{metric_prefix or DEFAULT_METRIC_PREFIX}`")

    datasource_uid = provisioning.datasource.get("uid", "") if provisioning.datasource else ""
    datasource_type = provisioning.datasource.get("type", "") if provisioning.datasource else ""
    if datasource_uid or datasource_type:
        lines.append(f"Datasource: `{datasource_uid or 'unknown'}` ({datasource_type or 'unknown'})")
    if provisioning.requested_mode and provisioning.requested_mode not in ("auto", provisioning.mode):
        lines.append(f"Requested mode: `{provisioning.requested_mode}`")
    lines.append("")

    if provisioning.provisioning_error:
        lines.append(f"Grafana provisioning failed: {provisioning.provisioning_error}")
        lines.append("")

    if provisioning.notes:
        for note in provisioning.notes:
            lines.append(f"Note: {note}")
        lines.append("")

    if commands.get("dashboards"):
        if provisioning.created_dashboards:
            lines.append("Created Grafana dashboards:")
            for dashboard in provisioning.created_dashboards:
                lines.append(f"- `{dashboard.get('title', 'dashboard')}`: {dashboard.get('url', '')}")
        else:
            lines.append("Suggested Grafana panels:")
            if dashboards:
                for dashboard in dashboards[:5]:
                    title = dashboard.get("title", "panel")
                    promql = dashboard.get("promql", "")
                    panel_type = dashboard.get("panel_type", dashboard.get("type", "timeseries"))
                    lines.append(f"- `{title}` ({panel_type}): `{promql}`")
            else:
                lines.append("- No dashboard suggestions were generated for the current diff.")
        lines.append("")

    if commands.get("alerts"):
        if provisioning.created_alerts:
            lines.append("Created Grafana alert rules:")
            for alert in provisioning.created_alerts:
                lines.append(f"- `{alert.get('title', 'alert')}` (uid: `{alert.get('uid', '')}`)")
            alerting_url = provisioning.created_alerts[0].get("alerting_url", "") if provisioning.created_alerts else ""
            if alerting_url:
                lines.append(f"View alerts: {alerting_url}")
        else:
            lines.append("Suggested alert rules:")
            if alerts:
                for alert in alerts[:5]:
                    name = alert.get("name", "alert")
                    expr = alert.get("expr", "")
                    duration = alert.get("for", "5m")
                    severity = alert.get("severity", "warning")
                    summary = alert.get("summary", "")
                    lines.append(f"- `{name}` [{severity}] for `{duration}`: `{expr}`")
                    if summary:
                        lines.append(f"  Summary: {summary}")
            else:
                lines.append("- No alert suggestions were generated for the current diff.")
        lines.append("")

    if provisioning.artifact_paths:
        lines.append("Artifact files:")
        for path in provisioning.artifact_paths:
            lines.append(f"- `{path}`")
        lines.append("")

    if not provisioning.created_dashboards and not provisioning.created_alerts and not provisioning.artifact_paths:
        lines.append("These are generated suggestions only; no dashboards or alerts were created automatically.")
    return "\n".join(lines)


def build_inline_comments(gaps: List[dict], files: Dict[str, dict], max_comments: int) -> List[dict]:
    comments = []
    for g in gaps:
        path = g.get("file")
        line = g.get("line")
        if not path or not line:
            continue
        file_info = files.get(path)
        if not file_info:
            continue
        if line not in file_info["added_line_numbers"]:
            continue
        body = f"ObservaAI: {g.get('message','').strip()}\nSuggestion: {g.get('suggestion','').strip()}"
        comments.append({"path": path, "line": int(line), "side": "RIGHT", "body": body})
        if len(comments) >= max_comments:
            break
    return comments


def post_pr_review(repo: str, pr_number: int, token: str, body: str, comments: List[dict]):
    url = f"{GITHUB_API}/repos/{repo}/pulls/{pr_number}/reviews"
    payload = {
        "body": body,
        "event": "COMMENT",
        "comments": comments,
    }
    resp = gh_request("POST", url, token, json=payload)
    if resp.status_code >= 300:
        raise RuntimeError(f"Failed to post review: {resp.status_code} {resp.text}")


def post_issue_comment(repo: str, pr_number: int, token: str, body: str):
    url = f"{GITHUB_API}/repos/{repo}/issues/{pr_number}/comments"
    payload = {"body": body}
    resp = gh_request("POST", url, token, json=payload)
    if resp.status_code >= 300:
        raise RuntimeError(f"Failed to post comment: {resp.status_code} {resp.text}")


def grafana_request(
    method: str,
    grafana_url: str,
    token: str,
    path: str,
    basic_auth: tuple[str, str] | None = None,
    **kwargs,
) -> requests.Response:
    if not grafana_url or (not token and not basic_auth):
        raise RuntimeError("Grafana integration is not configured")
    url = f"{grafana_url.rstrip('/')}{path}"
    headers = kwargs.pop("headers", {})
    headers.update({"Accept": "application/json", "Content-Type": "application/json"})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    response = requests.request(method, url, headers=headers, timeout=60, auth=basic_auth, **kwargs)
    return response


def grafana_get_org_id(grafana_url: str, token: str, basic_auth: tuple[str, str] | None = None) -> int:
    response = grafana_request("GET", grafana_url, token, "/api/org", basic_auth=basic_auth)
    if response.status_code >= 300:
        raise RuntimeError(f"Failed to load Grafana org: {response.status_code} {response.text}")
    return int((response.json() or {}).get("id", 1))


def grafana_get_or_create_folder(
    grafana_url: str,
    token: str,
    title: str,
    uid: str,
    basic_auth: tuple[str, str] | None = None,
) -> dict:
    response = grafana_request("GET", grafana_url, token, "/api/folders", basic_auth=basic_auth)
    if response.status_code >= 300:
        raise RuntimeError(f"Failed to list Grafana folders: {response.status_code} {response.text}")
    folders = response.json() or []
    for folder in folders:
        if folder.get("uid") == uid or folder.get("title") == title:
            return folder

    response = grafana_request(
        "POST",
        grafana_url,
        token,
        "/api/folders",
        basic_auth=basic_auth,
        json={"uid": uid, "title": title},
    )
    if response.status_code >= 300:
        raise RuntimeError(f"Failed to create Grafana folder: {response.status_code} {response.text}")
    return response.json()


def grafana_find_datasource(
    grafana_url: str,
    token: str,
    preferred_uid: str = "",
    basic_auth: tuple[str, str] | None = None,
) -> dict:
    if preferred_uid:
        response = grafana_request(
            "GET",
            grafana_url,
            token,
            f"/api/datasources/uid/{preferred_uid}",
            basic_auth=basic_auth,
        )
        if response.status_code >= 300:
            raise RuntimeError(
                f"Failed to load Grafana datasource {preferred_uid}: {response.status_code} {response.text}"
            )
        return response.json()

    response = grafana_request("GET", grafana_url, token, "/api/datasources", basic_auth=basic_auth)
    if response.status_code >= 300:
        raise RuntimeError(f"Failed to list Grafana datasources: {response.status_code} {response.text}")

    datasources = response.json() or []
    for datasource in datasources:
        if str(datasource.get("type", "")).lower() == "prometheus":
            return datasource
    if datasources:
        return datasources[0]
    raise RuntimeError("No Grafana datasource is available for dashboard or alert creation")


def build_dashboard_payload(
    pr_number: int,
    service_name: str,
    folder_uid: str,
    datasource: dict,
    dashboards: List[dict],
) -> dict:
    datasource_type = str(datasource.get("type", "prometheus"))
    datasource_uid = str(datasource.get("uid", ""))
    panels = []
    next_x = 0
    next_y = 0
    row_height = 0
    refresh = DEFAULT_REFRESH
    for index, dashboard in enumerate(dashboards[:6], start=1):
        title = dashboard.get("title", f"Panel {index}")
        promql = dashboard.get("promql", "")
        panel_type = dashboard.get("panel_type", dashboard.get("type", "timeseries"))
        width = clamp_int(dashboard.get("width"), 12, 6, 24)
        height = clamp_int(dashboard.get("height"), 8, 4, 16)
        if next_x + width > 24:
            next_x = 0
            next_y += row_height
            row_height = 0

        x_pos = next_x
        y_pos = next_y
        next_x += width
        row_height = max(row_height, height)
        if next_x >= 24:
            next_x = 0
            next_y += row_height
            row_height = 0

        refresh = str(dashboard.get("refresh", refresh) or refresh)
        description = str(dashboard.get("description", "")).strip()
        legend = str(dashboard.get("legend", "")).strip()
        unit = str(dashboard.get("unit", "short") or "short")
        thresholds = build_threshold_steps(dashboard.get("thresholds", []) or [])
        target = {
            "refId": "A",
            "expr": promql,
            "datasource": {"type": datasource_type, "uid": datasource_uid},
        }
        if legend:
            target["legendFormat"] = legend

        panels.append(
            {
                "id": index,
                "type": panel_type,
                "title": title,
                "description": description,
                "datasource": {"type": datasource_type, "uid": datasource_uid},
                "targets": [target],
                "fieldConfig": {
                    "defaults": {
                        "unit": unit,
                        "thresholds": thresholds,
                    },
                    "overrides": [],
                },
                "options": {
                    "legend": {
                        "displayMode": "list",
                        "placement": "bottom",
                    }
                },
                "gridPos": {"h": height, "w": width, "x": x_pos, "y": y_pos},
            }
        )

    title_prefix = service_name or "ObservaAI"
    return {
        "dashboard": {
            "id": None,
            "uid": slugify(f"observaai-pr-{pr_number}-dashboard"),
            "title": f"{title_prefix} PR {pr_number} Overview",
            "tags": ["observaai", f"pr-{pr_number}"],
            "timezone": "browser",
            "schemaVersion": 39,
            "version": 0,
            "refresh": refresh,
            "panels": panels,
        },
        "folderUid": folder_uid,
        "message": f"ObservaAI auto-created dashboard for PR #{pr_number}",
        "overwrite": True,
    }


def grafana_create_dashboard(
    grafana_url: str,
    token: str,
    pr_number: int,
    service_name: str,
    folder_uid: str,
    datasource: dict,
    dashboards: List[dict],
    basic_auth: tuple[str, str] | None = None,
) -> dict:
    payload = build_dashboard_payload(pr_number, service_name, folder_uid, datasource, dashboards)
    response = grafana_request(
        "POST",
        grafana_url,
        token,
        "/api/dashboards/db",
        basic_auth=basic_auth,
        json=payload,
    )
    if response.status_code >= 300:
        raise RuntimeError(f"Failed to create Grafana dashboard: {response.status_code} {response.text}")
    data = response.json()
    return {
        "title": payload["dashboard"]["title"],
        "uid": data.get("uid") or payload["dashboard"]["uid"],
        "url": f"{grafana_url.rstrip('/')}{data.get('url', '')}",
    }


def build_alert_payload(
    pr_number: int,
    org_id: int,
    folder_uid: str,
    datasource: dict,
    alert: dict,
    index: int,
) -> dict:
    datasource_type = str(datasource.get("type", "prometheus"))
    datasource_uid = str(datasource.get("uid", ""))
    title = str(alert.get("name", f"PR {pr_number} Alert {index}"))
    expr = str(alert.get("expr", "")).strip()
    if not expr:
        raise RuntimeError(f"Alert {title} does not contain an expression")

    return {
        "title": title,
        "ruleGroup": slugify(f"observaai-pr-{pr_number}", max_length=20),
        "folderUID": folder_uid,
        "noDataState": "OK",
        "execErrState": "Alerting",
        "for": str(alert.get("for", "5m")),
        "orgId": org_id,
        "uid": slugify(f"observaai-pr-{pr_number}-{title}"),
        "condition": "B",
        "annotations": {
            "summary": str(alert.get("summary", title)),
            "runbook_url": f"https://github.com/BrawlerXull/Cummins-Hack/pull/{pr_number}",
        },
        "labels": {
            "severity": str(alert.get("severity", "warning")),
            "source": "observaai",
            "pr": str(pr_number),
        },
        "data": [
            {
                "refId": "A",
                "queryType": "",
                "relativeTimeRange": {"from": 600, "to": 0},
                "datasourceUid": datasource_uid,
                "model": {
                    "refId": "A",
                    "expr": expr,
                    "editorMode": "code",
                    "datasource": {"type": datasource_type, "uid": datasource_uid},
                    "intervalMs": 1000,
                    "maxDataPoints": 43200,
                    "instant": True,
                    "range": False,
                },
            },
            {
                "refId": "B",
                "queryType": "",
                "relativeTimeRange": {"from": 0, "to": 0},
                "datasourceUid": "__expr__",
                "model": {
                    "refId": "B",
                    "datasource": {"type": "__expr__", "uid": "__expr__"},
                    "type": "classic_conditions",
                    "expression": "A",
                    "intervalMs": 1000,
                    "maxDataPoints": 43200,
                    "conditions": [
                        {
                            "type": "query",
                            "query": {"params": ["A"]},
                            "reducer": {"type": "last", "params": []},
                            "evaluator": {"type": "gt", "params": [0]},
                            "operator": {"type": "and"},
                        }
                    ],
                },
            },
        ],
        "provenance": "api",
        "isPaused": False,
    }


def grafana_list_alert_rules(
    grafana_url: str,
    token: str,
    basic_auth: tuple[str, str] | None = None,
) -> List[dict]:
    response = grafana_request(
        "GET",
        grafana_url,
        token,
        "/api/v1/provisioning/alert-rules",
        basic_auth=basic_auth,
    )
    if response.status_code >= 300:
        raise RuntimeError(f"Failed to list Grafana alert rules: {response.status_code} {response.text}")
    return response.json() or []


def grafana_upsert_alerts(
    grafana_url: str,
    token: str,
    pr_number: int,
    org_id: int,
    folder_uid: str,
    datasource: dict,
    alerts: List[dict],
    basic_auth: tuple[str, str] | None = None,
) -> List[dict]:
    existing_by_uid = {
        item.get("uid"): item for item in grafana_list_alert_rules(grafana_url, token, basic_auth=basic_auth)
    }
    created_alerts = []
    for index, alert in enumerate(alerts[:5], start=1):
        payload = build_alert_payload(pr_number, org_id, folder_uid, datasource, alert, index)
        headers = {"X-Disable-Provenance": "true"}
        if payload["uid"] in existing_by_uid:
            response = grafana_request(
                "PUT",
                grafana_url,
                token,
                f"/api/v1/provisioning/alert-rules/{payload['uid']}",
                basic_auth=basic_auth,
                headers=headers,
                json=payload,
            )
        else:
            response = grafana_request(
                "POST",
                grafana_url,
                token,
                "/api/v1/provisioning/alert-rules",
                basic_auth=basic_auth,
                headers=headers,
                json=payload,
            )
        if response.status_code >= 300:
            raise RuntimeError(f"Failed to create Grafana alert rule: {response.status_code} {response.text}")
        data = response.json() or {}
        created_alerts.append(
            {
                "title": data.get("title", payload["title"]),
                "uid": data.get("uid", payload["uid"]),
                "alerting_url": f"{grafana_url.rstrip('/')}/alerting/list",
            }
        )
    return created_alerts


def build_alert_payloads(
    pr_number: int,
    org_id: int,
    folder_uid: str,
    datasource: dict,
    alerts: List[dict],
) -> List[dict]:
    payloads = []
    for index, alert in enumerate(alerts[:5], start=1):
        payloads.append(build_alert_payload(pr_number, org_id, folder_uid, datasource, alert, index))
    return payloads


def build_artifact_bundle(
    pr_number: int,
    service_name: str,
    commands: dict,
    dashboards: List[dict],
    alerts: List[dict],
    mode: str,
) -> ProvisioningResult:
    datasource = build_assumed_datasource(
        mode,
        preferred_uid=os.environ.get("GRAFANA_DATASOURCE_UID", "").strip(),
    )
    folder_uid = slugify(f"observaai-pr-{pr_number}")
    folder_title = f"ObservaAI PR {pr_number}"
    result = ProvisioningResult(
        mode="artifact",
        requested_mode=mode,
        datasource=datasource,
        folder_title=folder_title,
        folder_uid=folder_uid,
    )

    artifact_dir = build_artifact_directory(pr_number)
    metadata = {
        "pr_number": pr_number,
        "service_name": service_name or "ObservaAI",
        "mode": result.mode,
        "requested_mode": mode,
        "datasource": datasource,
        "folder_uid": folder_uid,
        "folder_title": folder_title,
        "commands": {
            "dashboards": bool(commands.get("dashboards")),
            "alerts": bool(commands.get("alerts")),
            "plan": bool(commands.get("plan")),
        },
        "artifacts": {},
    }

    if commands.get("dashboards") and dashboards:
        dashboard_payload = build_dashboard_payload(pr_number, service_name, folder_uid, datasource, dashboards)
        dashboard_path = artifact_dir / "dashboard.json"
        relative_path = write_json_artifact(dashboard_path, dashboard_payload)
        result.artifact_paths.append(relative_path)
        metadata["artifacts"]["dashboard"] = relative_path

    if commands.get("alerts") and alerts:
        alert_payloads = build_alert_payloads(pr_number, 1, folder_uid, datasource, alerts)
        alerts_path = artifact_dir / "alerts.json"
        relative_path = write_json_artifact(alerts_path, alert_payloads)
        result.artifact_paths.append(relative_path)
        metadata["artifacts"]["alerts"] = relative_path

    if result.artifact_paths:
        metadata_path = artifact_dir / "metadata.json"
        relative_path = write_json_artifact(metadata_path, metadata)
        result.artifact_paths.append(relative_path)
        result.notes.append("Grafana credentials were unavailable, so ObservaAI wrote production-shaped Grafana payloads as local artifacts.")

    return result


def provision_grafana_resources(
    pr_number: int,
    service_name: str,
    commands: dict,
    dashboards: List[dict],
    alerts: List[dict],
) -> ProvisioningResult:
    requested_mode = str(commands.get("requested_mode", "") or "")
    mode = resolve_observaai_mode(requested_mode)
    connection = resolve_grafana_connection(mode)

    if mode == "artifact" or not connection.is_configured:
        return build_artifact_bundle(pr_number, service_name, commands, dashboards, alerts, mode)

    datasource = grafana_find_datasource(
        connection.url,
        connection.token,
        preferred_uid=connection.preferred_uid,
        basic_auth=connection.basic_auth,
    )
    org_id = grafana_get_org_id(connection.url, connection.token, basic_auth=connection.basic_auth)
    folder = grafana_get_or_create_folder(
        connection.url,
        connection.token,
        title=f"ObservaAI PR {pr_number}",
        uid=slugify(f"observaai-pr-{pr_number}"),
        basic_auth=connection.basic_auth,
    )

    result = ProvisioningResult(
        mode="demo" if mode == "demo" else "real",
        requested_mode=requested_mode,
        datasource=datasource,
        folder_title=str(folder.get("title", "")),
        folder_uid=str(folder.get("uid", "")),
    )
    if mode == "demo" and connection.basic_auth and not connection.token:
        result.notes.append("Demo mode is using local Grafana basic auth credentials instead of a bearer token.")
    if commands.get("dashboards") and dashboards:
        result.created_dashboards = [
            grafana_create_dashboard(
                connection.url,
                connection.token,
                pr_number,
                service_name,
                str(folder.get("uid", "")),
                datasource,
                dashboards,
                basic_auth=connection.basic_auth,
            )
        ]
    if commands.get("alerts") and alerts:
        result.created_alerts = grafana_upsert_alerts(
            connection.url,
            connection.token,
            pr_number,
            org_id,
            str(folder.get("uid", "")),
            datasource,
            alerts,
            basic_auth=connection.basic_auth,
        )
    return result


def analyze_pr_observability(repo: str, pr_number: int) -> Tuple[Dict[str, dict], List[dict], List[dict], List[dict]]:
    token = os.environ.get("GITHUB_TOKEN")

    diff_text = fetch_pr_diff(repo, pr_number, token)
    files = parse_diff(diff_text)
    heuristics = heuristic_gaps(files)

    service_name = os.environ.get("OBSERVA_SERVICE_NAME", "")
    metric_prefix = os.environ.get("OBSERVA_DEFAULT_METRIC_PREFIX", "")
    team_tags = os.environ.get("OBSERVA_TEAM_TAGS", "")

    diff_snippet = "\n".join(diff_text.splitlines()[:800])
    prompt = build_prompt(diff_snippet, service_name, metric_prefix, team_tags)

    ai_result = {}
    api_key = os.environ.get("GEMINI_API_KEY", "")
    if api_key:
        try:
            ai_result = call_gemini(
                prompt,
                api_key=api_key,
                api_base=os.environ.get("GEMINI_API_BASE", ""),
                model=os.environ.get("GEMINI_MODEL", ""),
            )
        except Exception as e:
            print(f"Gemini call failed, continuing with heuristics: {e}", file=sys.stderr)

    gaps, dashboards, alerts = merge_results(heuristics, ai_result)
    if not dashboards or not alerts:
        fallback_dashboards, fallback_alerts = fallback_suggestions(gaps, metric_prefix)
        if not dashboards:
            dashboards = fallback_dashboards
        if not alerts:
            alerts = fallback_alerts

    return files, gaps, dashboards, alerts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=False, type=int)
    parser.add_argument("--event", required=False)
    parser.add_argument("--comment-body", required=False)
    parser.add_argument("--post-comment", action="store_true")
    parser.add_argument("--mode", choices=("pr-review", "comment-command"), default="pr-review")
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")

    event = load_event(args.event)
    pr_number = args.pr
    if pr_number is None:
        pr_number = int(event.get("issue", {}).get("number", 0) or 0)
    if pr_number <= 0:
        print("A pull request number is required", file=sys.stderr)
        sys.exit(1)

    if args.mode == "comment-command":
        has_pr_event = bool(event.get("issue", {}).get("pull_request"))
        if not has_pr_event and not args.comment_body:
            print("Comment-command mode requires a PR issue_comment event or --comment-body for CLI usage.", file=sys.stderr)
            sys.exit(1)
        if has_pr_event and should_ignore_comment(event) and not args.comment_body:
            sys.exit(0)

        comment_body = args.comment_body or str((event.get("comment") or {}).get("body", ""))
        commands = detect_comment_commands(comment_body)
        if not (commands.get("dashboards") or commands.get("alerts") or commands.get("plan")):
            print("No supported ObservaAI command found in comment body.", file=sys.stderr)
            sys.exit(1)
        _, _, dashboards, alerts = analyze_pr_observability(args.repo, pr_number)
        metric_prefix = os.environ.get("OBSERVA_DEFAULT_METRIC_PREFIX", "").strip() or DEFAULT_METRIC_PREFIX
        provisioning = ProvisioningResult(
            mode="plan" if commands.get("plan") and not (commands.get("dashboards") or commands.get("alerts")) else "suggestion",
            requested_mode=str(commands.get("requested_mode", "") or ""),
        )
        if commands.get("dashboards") or commands.get("alerts"):
            try:
                provisioning = provision_grafana_resources(
                    pr_number,
                    os.environ.get("OBSERVA_SERVICE_NAME", ""),
                    commands,
                    dashboards,
                    alerts,
                )
            except Exception as e:
                provisioning = build_artifact_bundle(
                    pr_number,
                    os.environ.get("OBSERVA_SERVICE_NAME", ""),
                    commands,
                    dashboards,
                    alerts,
                    resolve_observaai_mode(str(commands.get("requested_mode", "") or "")),
                )
                provisioning.provisioning_error = str(e)
                provisioning.notes.append("ObservaAI fell back to artifact mode after Grafana provisioning failed.")
        response = build_command_response(
            pr_number,
            commands,
            dashboards,
            alerts,
            provisioning=provisioning,
            metric_prefix=metric_prefix,
        )
        should_post_comment = (has_pr_event and not args.comment_body) or args.post_comment
        if should_post_comment:
            if not token:
                print("GITHUB_TOKEN is required to post a PR comment.", file=sys.stderr)
                sys.exit(1)
            post_issue_comment(args.repo, pr_number, token, response)
        else:
            print(response)
        sys.exit(0)

    is_fork = bool(event.get("pull_request", {}).get("head", {}).get("repo", {}).get("fork"))

    if is_fork:
        msg = "ObservaAI: Skipping AI analysis for forked PRs to avoid secret exposure."
        try:
            if not token:
                raise RuntimeError("GITHUB_TOKEN is required to post a PR comment.")
            post_issue_comment(args.repo, pr_number, token, msg)
        except Exception as e:
            print(f"Fork PR: unable to comment (continuing): {e}", file=sys.stderr)
        sys.exit(0)

    files, gaps, dashboards, alerts = analyze_pr_observability(args.repo, pr_number)

    max_inline = read_int_env("OBSERVA_MAX_INLINE_COMMENTS", 10)
    inline_comments = build_inline_comments(gaps, files, max_inline)
    summary = build_review_summary(gaps, dashboards, alerts)

    try:
        if not token:
            raise RuntimeError("GITHUB_TOKEN is required to post a PR review.")
        post_pr_review(args.repo, pr_number, token, summary, inline_comments)
    except Exception as e:
        print(f"Failed to post PR review: {e}", file=sys.stderr)
        # Fallback: try issue comment with summary only
        try:
            if not token:
                raise RuntimeError("GITHUB_TOKEN is required to post a PR comment.")
            post_issue_comment(args.repo, pr_number, token, summary)
        except Exception as e2:
            print(f"Failed to post issue comment: {e2}", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
