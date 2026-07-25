"""Incident lifecycle, as seen by an HTTP client."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
import pytest

INCIDENTS = "/api/v1/incidents"

MakeIncident = Callable[..., dict[str, Any]]


def test_create_returns_full_incident(make_incident: MakeIncident) -> None:
    incident = make_incident(metadata={"namespace": "oncall-demo"}, alert_source="prometheus")

    assert incident["id"]
    assert incident["status"] == "triggered"
    assert incident["severity"] == "low"
    assert incident["service_name"] == "blackbox-svc"
    assert incident["alert_source"] == "prometheus"
    assert incident["metadata"] == {"namespace": "oncall-demo"}
    assert incident["resolved_at"] is None
    assert incident["actions_taken"] == []
    assert [e["event"] for e in incident["timeline"]] == ["incident_created"]


def test_alert_source_defaults_to_manual(make_incident: MakeIncident) -> None:
    assert make_incident()["alert_source"] == "manual"


@pytest.mark.parametrize(
    "payload",
    [
        {"title": "missing fields"},
        {"title": "t", "description": "d", "severity": "catastrophic", "service_name": "s"},
    ],
)
def test_create_rejects_invalid_payload(api: httpx.Client, payload: dict[str, Any]) -> None:
    assert api.post(f"{INCIDENTS}/", json=payload).status_code == 422


def test_get_returns_created_incident(api: httpx.Client, make_incident: MakeIncident) -> None:
    created = make_incident()
    response = api.get(f"{INCIDENTS}/{created['id']}")

    assert response.status_code == 200
    assert response.json()["title"] == created["title"]


def test_delete_removes_incident(api: httpx.Client, make_incident: MakeIncident) -> None:
    incident_id = make_incident()["id"]

    assert api.delete(f"{INCIDENTS}/{incident_id}").status_code == 204
    assert api.get(f"{INCIDENTS}/{incident_id}").status_code == 404
    assert api.delete(f"{INCIDENTS}/{incident_id}").status_code == 404


def test_get_unknown_incident_is_404(api: httpx.Client) -> None:
    assert api.get(f"{INCIDENTS}/does-not-exist").status_code == 404


def test_list_includes_new_incident_and_counts(api: httpx.Client, make_incident: MakeIncident) -> None:
    created = make_incident()
    body = api.get(f"{INCIDENTS}/", params={"page_size": 100}).json()

    for key in ("incidents", "total", "page", "page_size", "has_next", "total_active", "total_resolved"):
        assert key in body
    assert body["total"] >= 1
    assert created["id"] in {i["id"] for i in body["incidents"]}


def test_list_filters_by_status(api: httpx.Client, make_incident: MakeIncident) -> None:
    created = make_incident()
    api.post(f"{INCIDENTS}/{created['id']}/resolve", params={"resolution": "done", "user": "bb"})

    resolved = api.get(f"{INCIDENTS}/", params={"status": "resolved", "page_size": 100}).json()
    assert all(i["status"] == "resolved" for i in resolved["incidents"])
    assert created["id"] in {i["id"] for i in resolved["incidents"]}


def test_acknowledge_then_resolve(api: httpx.Client, make_incident: MakeIncident) -> None:
    incident_id = make_incident()["id"]

    ack = api.post(f"{INCIDENTS}/{incident_id}/acknowledge", params={"user": "bb-user"})
    assert ack.status_code == 200
    assert ack.json()["success"] is True
    acked = api.get(f"{INCIDENTS}/{incident_id}").json()
    assert acked["status"] == "acknowledged"
    assert acked["assignee"] == "bb-user"

    res = api.post(f"{INCIDENTS}/{incident_id}/resolve", params={"resolution": "restarted pod", "user": "bb-user"})
    assert res.status_code == 200
    resolved = api.get(f"{INCIDENTS}/{incident_id}").json()
    assert resolved["status"] == "resolved"
    assert resolved["resolution"] == "restarted pod"
    assert resolved["resolved_at"] is not None

    events = [e["event"] for e in api.get(f"{INCIDENTS}/{incident_id}/timeline").json()["timeline"]]
    assert events == ["incident_created", "acknowledged", "resolved"]


def test_acknowledge_and_resolve_require_parameters(api: httpx.Client, make_incident: MakeIncident) -> None:
    incident_id = make_incident()["id"]
    assert api.post(f"{INCIDENTS}/{incident_id}/acknowledge").status_code == 422
    assert api.post(f"{INCIDENTS}/{incident_id}/resolve", params={"user": "bb"}).status_code == 422


def test_patch_updates_editable_fields(api: httpx.Client, make_incident: MakeIncident) -> None:
    incident_id = make_incident()["id"]
    response = api.patch(
        f"{INCIDENTS}/{incident_id}",
        json={"status": "acknowledged", "assignee": "bb-user", "notes": "looking into it"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "acknowledged"
    assert body["assignee"] == "bb-user"
    events = [e["event"] for e in body["timeline"]]
    assert events[-3:] == ["status_changed", "assigned", "note_added"]


def test_patch_unknown_incident_is_404(api: httpx.Client) -> None:
    assert api.patch(f"{INCIDENTS}/does-not-exist", json={"assignee": "x"}).status_code == 404


def test_related_incidents(api: httpx.Client, make_incident: MakeIncident) -> None:
    first = make_incident(service_name="blackbox-related")
    make_incident(service_name="blackbox-related")

    response = api.get(f"{INCIDENTS}/{first['id']}/related")
    assert response.status_code == 200
    related = response.json()["related_incidents"]
    assert related, "a second incident for the same service should be related"
    assert first["id"] not in {r["id"] for r in related}


def test_analysis_of_unknown_incident_is_404(api: httpx.Client) -> None:
    # Reading the analysis of a real incident starts a Gemini analysis, so the
    # suite only checks the error path here to avoid spending model quota.
    assert api.get(f"{INCIDENTS}/does-not-exist/analysis").status_code == 404


def test_reports(api: httpx.Client, make_incident: MakeIncident) -> None:
    created = make_incident()
    incident_id = created["id"]

    as_json = api.get(f"{INCIDENTS}/{incident_id}/report/json")
    assert as_json.status_code == 200
    assert as_json.json()["incident"]["id"] == incident_id
    assert "timeline" in as_json.json()

    as_md = api.get(f"{INCIDENTS}/{incident_id}/report/markdown")
    assert as_md.status_code == 200
    assert as_md.headers["content-type"].startswith("text/markdown")
    assert created["title"] in as_md.text
