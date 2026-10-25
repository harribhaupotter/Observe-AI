from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

JSONValue = dict[str, Any] | list[Any] | str | int | float | bool | None


class SchemaValidationError(ValueError):
    """Raised when a tool call or protocol request is invalid."""


def _require_mapping(payload: Any, *, context: str) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise SchemaValidationError(f"{context} must be an object")
    return payload


def _require_string(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise SchemaValidationError(f"{key} must be a non-empty string")
    return value.strip()


def _require_int(payload: dict[str, Any], key: str) -> int:
    value = payload.get(key)
    if not isinstance(value, int):
        raise SchemaValidationError(f"{key} must be an integer")
    return value


def _optional_string(payload: dict[str, Any], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise SchemaValidationError(f"{key} must be a string")
    trimmed = value.strip()
    return trimmed or None


def _optional_int(payload: dict[str, Any], key: str, default: int) -> int:
    value = payload.get(key, default)
    if not isinstance(value, int):
        raise SchemaValidationError(f"{key} must be an integer")
    return value


def _optional_bool(payload: dict[str, Any], key: str, default: bool) -> bool:
    value = payload.get(key, default)
    if not isinstance(value, bool):
        raise SchemaValidationError(f"{key} must be a boolean")
    return value


@dataclass(slots=True)
class AnalyzePRObservabilityInput:
    repo: str
    pr_number: int

    @classmethod
    def from_payload(cls, payload: Any) -> AnalyzePRObservabilityInput:
        data = _require_mapping(payload, context="analyze_pr_observability arguments")
        return cls(repo=_require_string(data, "repo"), pr_number=_require_int(data, "pr_number"))


@dataclass(slots=True)
class GenerateDashboardBundleInput:
    repo: str
    pr_number: int
    service_name: str | None = None
    mode: str | None = None

    @classmethod
    def from_payload(cls, payload: Any) -> GenerateDashboardBundleInput:
        data = _require_mapping(payload, context="generate_dashboard_bundle arguments")
        return cls(
            repo=_require_string(data, "repo"),
            pr_number=_require_int(data, "pr_number"),
            service_name=_optional_string(data, "service_name"),
            mode=_optional_string(data, "mode"),
        )


@dataclass(slots=True)
class ProvisionGrafanaResourcesInput:
    repo: str
    pr_number: int
    create_dashboards: bool = True
    create_alerts: bool = True

    @classmethod
    def from_payload(cls, payload: Any) -> ProvisionGrafanaResourcesInput:
        data = _require_mapping(payload, context="provision_grafana_resources arguments")
        return cls(
            repo=_require_string(data, "repo"),
            pr_number=_require_int(data, "pr_number"),
            create_dashboards=_optional_bool(data, "create_dashboards", True),
            create_alerts=_optional_bool(data, "create_alerts", True),
        )


@dataclass(slots=True)
class GetPRDetailsInput:
    repo: str
    pr_number: int

    @classmethod
    def from_payload(cls, payload: Any) -> GetPRDetailsInput:
        data = _require_mapping(payload, context="get_pr_details arguments")
        return cls(repo=_require_string(data, "repo"), pr_number=_require_int(data, "pr_number"))


@dataclass(slots=True)
class SearchRepoContextInput:
    query: str
    repo_root: str | None = None
    top_k: int = 5

    @classmethod
    def from_payload(cls, payload: Any) -> SearchRepoContextInput:
        data = _require_mapping(payload, context="search_repo_context arguments")
        return cls(
            query=_require_string(data, "query"),
            repo_root=_optional_string(data, "repo_root"),
            top_k=_optional_int(data, "top_k", 5),
        )


@dataclass(slots=True)
class ReviewPRInput:
    repo_owner: str
    repo_name: str
    pr_number: int
    repo_root: str | None = None

    @classmethod
    def from_payload(cls, payload: Any) -> ReviewPRInput:
        data = _require_mapping(payload, context="review_pr arguments")
        return cls(
            repo_owner=_require_string(data, "repo_owner"),
            repo_name=_require_string(data, "repo_name"),
            pr_number=_require_int(data, "pr_number"),
            repo_root=_optional_string(data, "repo_root"),
        )


@dataclass(slots=True)
class ParseCommentCommandInput:
    comment_body: str

    @classmethod
    def from_payload(cls, payload: Any) -> ParseCommentCommandInput:
        data = _require_mapping(payload, context="parse_comment_command arguments")
        return cls(comment_body=_require_string(data, "comment_body"))


@dataclass(slots=True)
class ToolDefinition:
    name: str
    description: str
    inputSchema: dict[str, Any]
    outputSchema: dict[str, Any] | None = None
    annotations: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        if self.outputSchema is None:
            payload.pop("outputSchema")
        if self.annotations is None:
            payload.pop("annotations")
        return payload


@dataclass(slots=True)
class ServerManifest:
    name: str
    version: str
    description: str
    transport: str
    tools: list[ToolDefinition] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["tools"] = [tool.to_dict() for tool in self.tools]
        return payload


@dataclass(slots=True)
class JSONRPCRequest:
    method: str
    request_id: str | int | None = None
    params: dict[str, Any] = field(default_factory=dict)
    jsonrpc: str = "2.0"

    @classmethod
    def from_dict(cls, payload: Any) -> JSONRPCRequest:
        data = _require_mapping(payload, context="request")
        method = _require_string(data, "method")
        params = data.get("params", {})
        if not isinstance(params, dict):
            raise SchemaValidationError("params must be an object")
        request_id = data.get("id")
        jsonrpc = data.get("jsonrpc", "2.0")
        if jsonrpc != "2.0":
            raise SchemaValidationError("jsonrpc must be '2.0'")
        if request_id is not None and not isinstance(request_id, (str, int)):
            raise SchemaValidationError("id must be a string, integer, or null")
        return cls(method=method, request_id=request_id, params=params, jsonrpc=jsonrpc)


@dataclass(slots=True)
class JSONRPCError:
    code: int
    message: str
    data: JSONValue = None

    def to_dict(self) -> dict[str, Any]:
        payload = {"code": self.code, "message": self.message}
        if self.data is not None:
            payload["data"] = self.data
        return payload


@dataclass(slots=True)
class JSONRPCResponse:
    request_id: str | int | None
    result: JSONValue = None
    error: JSONRPCError | None = None
    jsonrpc: str = "2.0"

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"jsonrpc": self.jsonrpc, "id": self.request_id}
        if self.error is not None:
            payload["error"] = self.error.to_dict()
        else:
            payload["result"] = self.result
        return payload


@dataclass(slots=True)
class MCPTextContent:
    text: str
    type: str = "text"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(slots=True)
class MCPToolResult:
    content: list[MCPTextContent]
    structuredContent: dict[str, Any] | None = None
    isError: bool = False

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "content": [item.to_dict() for item in self.content],
        }
        if self.structuredContent is not None:
            payload["structuredContent"] = self.structuredContent
        if self.isError:
            payload["isError"] = True
        return payload
