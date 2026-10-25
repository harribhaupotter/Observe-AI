"""Artifact mode: writes Grafana-ready JSON bundles to .observaai/artifacts/."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .config import ARTIFACT_DIRNAME, build_assumed_datasource, to_relative_path
from .grafana import (
    ProvisioningResult,
    build_alert_payloads,
    build_dashboard_payload,
    slugify,
)


def build_artifact_directory(pr_number: int) -> Path:
    return Path.cwd() / ARTIFACT_DIRNAME / f"pr-{pr_number}"


def write_json_artifact(path: Path, payload) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return to_relative_path(path)


def build_artifact_bundle(
    pr_number: int,
    service_name: str,
    commands: dict,
    dashboards: list[dict],
    alerts: list[dict],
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
    metadata: dict[str, Any] = {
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
        result.notes.append(
            "Grafana credentials were unavailable, so ObservaAI wrote production-shaped Grafana payloads as local artifacts."
        )

    return result
