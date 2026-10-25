"""PR comment commands (/observaai ...) and their responses."""

from __future__ import annotations

import re

from .config import DEFAULT_METRIC_PREFIX
from .grafana import ProvisioningResult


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


def should_ignore_comment(event: dict) -> bool:
    comment = event.get("comment", {}) or {}
    user = comment.get("user", {}) or {}
    login = str(user.get("login", "")).lower()
    if login.endswith("[bot]"):
        return True
    body = str(comment.get("body", ""))
    commands = detect_comment_commands(body)
    return not (commands.get("dashboards") or commands.get("alerts") or commands.get("plan"))


def build_command_response(
    pr_number: int,
    commands: dict[str, bool],
    dashboards: list[dict],
    alerts: list[dict],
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
