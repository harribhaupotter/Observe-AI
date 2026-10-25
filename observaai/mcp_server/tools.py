from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from observaai.mcp_server import __version__
from observaai.mcp_server.adapters import observaai_adapter, review_agent_adapter
from observaai.mcp_server.schemas import (
    AnalyzePRObservabilityInput,
    GenerateDashboardBundleInput,
    GetPRDetailsInput,
    MCPTextContent,
    MCPToolResult,
    ParseCommentCommandInput,
    ProvisionGrafanaResourcesInput,
    ReviewPRInput,
    SchemaValidationError,
    SearchRepoContextInput,
    ServerManifest,
    ToolDefinition,
)


class ToolNotFoundError(KeyError):
    """Raised when a requested tool does not exist."""


class ToolExecutionError(RuntimeError):
    """Raised when a tool runs but fails to produce a successful result."""


@dataclass(slots=True)
class MCPTool:
    definition: ToolDefinition
    input_loader: Callable[[Any], Any]
    handler: Callable[[Any], dict[str, Any]]


def _text_result(payload: dict[str, Any], *, is_error: bool = False) -> dict[str, Any]:
    return MCPToolResult(
        content=[MCPTextContent(text=json.dumps(payload, indent=2, sort_keys=True))],
        structuredContent=payload,
        isError=is_error,
    ).to_dict()


def _handle_analyze_pr_observability(arguments: Any) -> dict[str, Any]:
    payload = AnalyzePRObservabilityInput.from_payload(arguments)
    return observaai_adapter.analyze_pr_observability(payload.repo, payload.pr_number)


def _handle_generate_dashboard_bundle(arguments: Any) -> dict[str, Any]:
    payload = GenerateDashboardBundleInput.from_payload(arguments)
    return observaai_adapter.generate_dashboard_bundle(
        repo=payload.repo,
        pr_number=payload.pr_number,
        service_name=payload.service_name,
        mode=payload.mode,
    )


def _handle_provision_grafana_resources(arguments: Any) -> dict[str, Any]:
    payload = ProvisionGrafanaResourcesInput.from_payload(arguments)
    return observaai_adapter.provision_grafana_resources(
        repo=payload.repo,
        pr_number=payload.pr_number,
        create_dashboards=payload.create_dashboards,
        create_alerts=payload.create_alerts,
    )


def _handle_get_pr_details(arguments: Any) -> dict[str, Any]:
    payload = GetPRDetailsInput.from_payload(arguments)
    return observaai_adapter.get_pr_details(payload.repo, payload.pr_number)


def _handle_search_repo_context(arguments: Any) -> dict[str, Any]:
    payload = SearchRepoContextInput.from_payload(arguments)
    return review_agent_adapter.search_repo_context(
        query=payload.query,
        repo_root=payload.repo_root,
        top_k=payload.top_k,
    )


def _handle_review_pr(arguments: Any) -> dict[str, Any]:
    payload = ReviewPRInput.from_payload(arguments)
    return review_agent_adapter.review_pr(
        repo_owner=payload.repo_owner,
        repo_name=payload.repo_name,
        pr_number=payload.pr_number,
        repo_root=payload.repo_root,
    )


def _handle_parse_comment_command(arguments: Any) -> dict[str, Any]:
    payload = ParseCommentCommandInput.from_payload(arguments)
    return observaai_adapter.parse_comment_command(payload.comment_body)


TOOLS: dict[str, MCPTool] = {
    "analyze_pr_observability": MCPTool(
        definition=ToolDefinition(
            name="analyze_pr_observability",
            description="Analyze a GitHub pull request diff for observability gaps and monitoring suggestions.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo": {"type": "string", "description": "GitHub repository in owner/name form."},
                    "pr_number": {"type": "integer", "description": "GitHub pull request number."},
                },
                "required": ["repo", "pr_number"],
            },
            annotations={"readOnlyHint": True, "idempotentHint": True},
        ),
        input_loader=AnalyzePRObservabilityInput.from_payload,
        handler=_handle_analyze_pr_observability,
    ),
    "generate_dashboard_bundle": MCPTool(
        definition=ToolDefinition(
            name="generate_dashboard_bundle",
            description="Generate artifact-mode Grafana dashboard and alert JSON bundles for a pull request.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo": {"type": "string"},
                    "pr_number": {"type": "integer"},
                    "service_name": {"type": "string"},
                    "mode": {"type": "string", "enum": ["artifact", "auto", "demo", "real"]},
                },
                "required": ["repo", "pr_number"],
            },
            annotations={"idempotentHint": True},
        ),
        input_loader=GenerateDashboardBundleInput.from_payload,
        handler=_handle_generate_dashboard_bundle,
    ),
    "provision_grafana_resources": MCPTool(
        definition=ToolDefinition(
            name="provision_grafana_resources",
            description="Provision Grafana dashboards and alerts for a pull request using existing ObservaAI logic.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo": {"type": "string"},
                    "pr_number": {"type": "integer"},
                    "create_dashboards": {"type": "boolean", "default": True},
                    "create_alerts": {"type": "boolean", "default": True},
                },
                "required": ["repo", "pr_number"],
            },
            annotations={"destructiveHint": True, "idempotentHint": True},
        ),
        input_loader=ProvisionGrafanaResourcesInput.from_payload,
        handler=_handle_provision_grafana_resources,
    ),
    "get_pr_details": MCPTool(
        definition=ToolDefinition(
            name="get_pr_details",
            description="Fetch pull request metadata and a raw diff summary for a GitHub pull request.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo": {"type": "string"},
                    "pr_number": {"type": "integer"},
                },
                "required": ["repo", "pr_number"],
            },
            annotations={"readOnlyHint": True, "idempotentHint": True},
        ),
        input_loader=GetPRDetailsInput.from_payload,
        handler=_handle_get_pr_details,
    ),
    "search_repo_context": MCPTool(
        definition=ToolDefinition(
            name="search_repo_context",
            description="Run semantic repository context search using the existing review-agent indexing and retrieval pipeline.",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "repo_root": {"type": "string"},
                    "top_k": {"type": "integer", "default": 5},
                },
                "required": ["query"],
            },
            annotations={"readOnlyHint": True, "idempotentHint": True},
        ),
        input_loader=SearchRepoContextInput.from_payload,
        handler=_handle_search_repo_context,
    ),
    "review_pr": MCPTool(
        definition=ToolDefinition(
            name="review_pr",
            description="Run the existing review-agent pull request review pipeline and return structured findings.",
            inputSchema={
                "type": "object",
                "properties": {
                    "repo_owner": {"type": "string"},
                    "repo_name": {"type": "string"},
                    "pr_number": {"type": "integer"},
                    "repo_root": {"type": "string"},
                },
                "required": ["repo_owner", "repo_name", "pr_number"],
            },
            annotations={"readOnlyHint": True},
        ),
        input_loader=ReviewPRInput.from_payload,
        handler=_handle_review_pr,
    ),
    "parse_comment_command": MCPTool(
        definition=ToolDefinition(
            name="parse_comment_command",
            description="Parse an ObservaAI PR comment command into supported actions and requested mode.",
            inputSchema={
                "type": "object",
                "properties": {
                    "comment_body": {"type": "string"},
                },
                "required": ["comment_body"],
            },
            annotations={"readOnlyHint": True, "idempotentHint": True},
        ),
        input_loader=ParseCommentCommandInput.from_payload,
        handler=_handle_parse_comment_command,
    ),
}


def build_manifest() -> ServerManifest:
    return ServerManifest(
        name="observaai-mcp",
        version=__version__,
        description="ObservaAI MCP server for PR observability analysis, Grafana bundle generation, and review-agent workflows.",
        transport="stdio-jsonrpc",
        tools=[tool.definition for tool in TOOLS.values()],
    )


def list_tools() -> list[dict[str, Any]]:
    return [tool.definition.to_dict() for tool in TOOLS.values()]


def call_tool(name: str, arguments: Any) -> dict[str, Any]:
    tool = TOOLS.get(name)
    if tool is None:
        raise ToolNotFoundError(f"Unknown tool: {name}")
    try:
        return _text_result(tool.handler(arguments))
    except SchemaValidationError:
        raise
    except Exception as exc:
        return _text_result(
            {
                "tool": name,
                "error": str(exc),
            },
            is_error=True,
        )
