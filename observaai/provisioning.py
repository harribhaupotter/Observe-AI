"""Provision dashboards and alerts in Grafana, falling back to an artifact bundle on any failure."""

from __future__ import annotations

from .artifacts import build_artifact_bundle
from .config import resolve_grafana_connection, resolve_observaai_mode
from .grafana import (
    ProvisioningResult,
    grafana_create_dashboard,
    grafana_find_datasource,
    grafana_get_or_create_folder,
    grafana_get_org_id,
    grafana_upsert_alerts,
    slugify,
)


def provision_grafana_resources(
    pr_number: int,
    service_name: str,
    commands: dict,
    dashboards: list[dict],
    alerts: list[dict],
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
