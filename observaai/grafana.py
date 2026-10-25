"""Grafana HTTP API client and dashboard/alert payload builders."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any

import requests

from .config import DEFAULT_REFRESH, clamp_int


@dataclass
class ProvisioningResult:
    mode: str
    requested_mode: str = ""
    datasource: dict = field(default_factory=dict)
    folder_title: str = ""
    folder_uid: str = ""
    created_dashboards: list[dict] = field(default_factory=list)
    created_alerts: list[dict] = field(default_factory=list)
    artifact_paths: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    provisioning_error: str = ""


def build_threshold_steps(thresholds: list[dict]) -> dict:
    steps: list[dict[str, Any]] = [{"color": "green", "value": None}]
    for item in thresholds:
        if not isinstance(item, dict):
            continue
        value = item.get("value")
        if value is None:
            continue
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


def slugify(value: str, max_length: int = 40) -> str:
    normalized = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    if not normalized:
        normalized = "observaai"
    return normalized[:max_length].rstrip("-")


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
    dashboards: list[dict],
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
    dashboards: list[dict],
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
    repo: str | None = None,
) -> dict:
    # Link alerts back to the PR that introduced them. GITHUB_REPOSITORY is set
    # by GitHub Actions; without a repo the runbook link is omitted.
    repo = repo or os.environ.get("GITHUB_REPOSITORY")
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
            **({"runbook_url": f"https://github.com/{repo}/pull/{pr_number}"} if repo else {}),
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
) -> list[dict]:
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
    alerts: list[dict],
    basic_auth: tuple[str, str] | None = None,
) -> list[dict]:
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
    alerts: list[dict],
) -> list[dict]:
    payloads = []
    for index, alert in enumerate(alerts[:5], start=1):
        payloads.append(build_alert_payload(pr_number, org_id, folder_uid, datasource, alert, index))
    return payloads
