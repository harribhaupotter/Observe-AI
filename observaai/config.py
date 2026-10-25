"""Configuration: environment variables, output modes and Grafana connection settings."""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


DEFAULT_METRIC_PREFIX = "service"


DEFAULT_REFRESH = "30s"


DEFAULT_ARTIFACT_DATASOURCE_UID = "prometheus"


DEFAULT_ARTIFACT_DATASOURCE_NAME = "Prometheus"


DEFAULT_ARTIFACT_DATASOURCE_TYPE = "prometheus"


ARTIFACT_DIRNAME = ".observaai/artifacts"


VALID_OBSERVAAI_MODES = {"auto", "real", "artifact", "demo"}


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
    with open(path, encoding="utf-8") as f:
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
    uid = (
        preferred_uid
        or os.environ.get("OBSERVAAI_ARTIFACT_DATASOURCE_UID", "").strip()
        or DEFAULT_ARTIFACT_DATASOURCE_UID
    )
    datasource_type = (
        os.environ.get("OBSERVAAI_ARTIFACT_DATASOURCE_TYPE", "").strip() or DEFAULT_ARTIFACT_DATASOURCE_TYPE
    )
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
                or "http://localhost:3002"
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
