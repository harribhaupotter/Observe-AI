from __future__ import annotations

import os
from typing import Any

from observaai import artifacts as _artifacts
from observaai import commands as _commands
from observaai import diff as _diff
from observaai import github as _github
from observaai import pipeline as _pipeline
from observaai import provisioning as _provisioning


def _build_commands(
    *,
    dashboards: bool,
    alerts: bool,
    bundle: bool = False,
    plan: bool = False,
    requested_mode: str = "",
) -> dict[str, Any]:
    return {
        "dashboards": dashboards,
        "alerts": alerts,
        "bundle": bundle,
        "plan": plan,
        "requested_mode": requested_mode,
    }


def _build_diff_summary(files: dict[str, dict], diff_text: str) -> dict[str, Any]:
    changed_files = []
    total_added_lines = 0
    for path, info in files.items():
        added_line_numbers = sorted(info.get("added_line_numbers", set()))
        total_added_lines += len(added_line_numbers)
        changed_files.append(
            {
                "path": path,
                "added_lines": len(info.get("added_lines", [])),
                "first_added_line": added_line_numbers[0] if added_line_numbers else None,
            }
        )
    return {
        "changed_files_count": len(changed_files),
        "total_added_lines": total_added_lines,
        "changed_files": changed_files,
        "diff_line_count": len(diff_text.splitlines()),
    }


def analyze_pr_observability(repo: str, pr_number: int) -> dict[str, Any]:
    files, gaps, dashboards, alerts = _pipeline.analyze_pr_observability(repo, pr_number)
    return {
        "repo": repo,
        "pr_number": pr_number,
        "gaps": gaps,
        "dashboard_suggestions": dashboards,
        "alert_suggestions": alerts,
        "summary": {
            "changed_files_count": len(files),
            "gap_count": len(gaps),
            "dashboard_suggestion_count": len(dashboards),
            "alert_suggestion_count": len(alerts),
        },
    }


def generate_dashboard_bundle(
    repo: str,
    pr_number: int,
    service_name: str | None = None,
    mode: str | None = None,
) -> dict[str, Any]:
    _, _, dashboards, alerts = _pipeline.analyze_pr_observability(repo, pr_number)
    selected_service_name = service_name or os.environ.get("OBSERVA_SERVICE_NAME", "")
    requested_mode = (mode or "artifact").strip().lower()
    provisioning = _artifacts.build_artifact_bundle(
        pr_number=pr_number,
        service_name=selected_service_name,
        commands=_build_commands(
            dashboards=True,
            alerts=True,
            bundle=True,
            requested_mode=requested_mode,
        ),
        dashboards=dashboards,
        alerts=alerts,
        mode=requested_mode,
    )

    artifact_map: dict[str, str] = {}
    for path in provisioning.artifact_paths:
        if path.endswith("dashboard.json"):
            artifact_map["dashboard"] = path
        elif path.endswith("alerts.json"):
            artifact_map["alerts"] = path
        elif path.endswith("metadata.json"):
            artifact_map["metadata"] = path

    return {
        "repo": repo,
        "pr_number": pr_number,
        "mode": provisioning.mode,
        "requested_mode": provisioning.requested_mode,
        "artifact_paths": artifact_map,
        "payload_summary": {
            "dashboard_count": len(dashboards[:6]),
            "alert_count": len(alerts[:5]),
            "folder_uid": provisioning.folder_uid,
            "datasource": provisioning.datasource,
        },
        "notes": provisioning.notes,
    }


def provision_grafana_resources(
    repo: str,
    pr_number: int,
    create_dashboards: bool = True,
    create_alerts: bool = True,
) -> dict[str, Any]:
    _, _, dashboards, alerts = _pipeline.analyze_pr_observability(repo, pr_number)
    provisioning = _provisioning.provision_grafana_resources(
        pr_number=pr_number,
        service_name=os.environ.get("OBSERVA_SERVICE_NAME", ""),
        commands=_build_commands(
            dashboards=create_dashboards,
            alerts=create_alerts,
            bundle=create_dashboards and create_alerts,
        ),
        dashboards=dashboards,
        alerts=alerts,
    )
    return {
        "repo": repo,
        "pr_number": pr_number,
        "mode_used": provisioning.mode,
        "requested_mode": provisioning.requested_mode,
        "created_dashboard_urls": [item.get("url", "") for item in provisioning.created_dashboards],
        "created_alert_uids": [item.get("uid", "") for item in provisioning.created_alerts],
        "artifact_paths": provisioning.artifact_paths,
        "notes": provisioning.notes,
        "provisioning_error": provisioning.provisioning_error or None,
    }


def get_pr_details(repo: str, pr_number: int) -> dict[str, Any]:
    token = os.environ.get("GITHUB_TOKEN", "")
    metadata = _github.fetch_pr_metadata(repo, pr_number, token)
    diff_text = _github.fetch_pr_diff(repo, pr_number, token)
    files = _diff.parse_diff(diff_text)

    head = metadata.get("head", {}) if isinstance(metadata.get("head"), dict) else {}
    base = metadata.get("base", {}) if isinstance(metadata.get("base"), dict) else {}
    return {
        "repo": repo,
        "pr_number": pr_number,
        "metadata": {
            "title": metadata.get("title", ""),
            "body": metadata.get("body", ""),
            "state": metadata.get("state", ""),
            "author": ((metadata.get("user") or {}).get("login", "") if isinstance(metadata.get("user"), dict) else ""),
            "html_url": metadata.get("html_url", ""),
            "head_sha": head.get("sha", ""),
            "base_sha": base.get("sha", ""),
        },
        "raw_diff_summary": _build_diff_summary(files, diff_text),
    }


def parse_comment_command(comment_body: str) -> dict[str, Any]:
    commands = _commands.detect_comment_commands(comment_body)
    return {
        "comment_body": comment_body,
        "commands": commands,
        "is_supported": bool(commands.get("dashboards") or commands.get("alerts") or commands.get("plan")),
    }
