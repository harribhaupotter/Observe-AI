"""Black-box API tests: they only talk to a running AutoResolve API over HTTP.

Start the stack first (``docker compose up -d`` in ``AutoResolve/``), then run::

    uv run pytest tests/blackbox -q

Set ``AUTORESOLVE_API_URL`` to test a different instance. When the API is not
reachable, the whole suite is skipped instead of failing.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import httpx
import pytest

API_URL = os.environ.get("AUTORESOLVE_API_URL", "http://localhost:8000").rstrip("/")


@pytest.fixture(scope="session")
def api() -> Iterator[httpx.Client]:
    client = httpx.Client(base_url=API_URL, timeout=30.0)
    try:
        client.get("/health").raise_for_status()
    except httpx.HTTPError as exc:
        client.close()
        pytest.skip(f"AutoResolve API not reachable at {API_URL}: {exc}")
    yield client
    client.close()


@pytest.fixture
def make_incident(api: httpx.Client) -> Iterator[Callable[..., dict[str, Any]]]:
    """Create an incident through the API and return the response body.

    Low severity by default: high and critical incidents start Gemini analysis
    and automatic remediation in the background, which these tests avoid.
    Every incident created here is deleted when the test ends.
    """
    created: list[str] = []

    def _make(**overrides: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "title": f"blackbox {uuid.uuid4().hex[:8]}",
            "description": "Created by the black-box test suite",
            "severity": "low",
            "service_name": "blackbox-svc",
        }
        payload.update(overrides)
        response = api.post("/api/v1/incidents/", json=payload)
        assert response.status_code == 201, response.text
        body = response.json()
        created.append(body["id"])
        return body

    yield _make
    for incident_id in created:
        api.delete(f"/api/v1/incidents/{incident_id}")
