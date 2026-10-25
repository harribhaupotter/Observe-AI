# ObservaAI MCP Server

This package exposes ObservaAI and review-agent capabilities over a small line-delimited JSON-RPC protocol on stdin/stdout. It is a custom protocol, not the official MCP SDK; AutoResolve's server (`AutoResolve/core_api/mcp_server.py`) is the one built on the official SDK.

The server is intentionally thin:

- `server.py` handles stdio transport and request routing.
- `tools.py` defines the manifest and tool registry.
- `schemas.py` validates request payloads with dataclasses.
- `adapters/observaai_adapter.py` wraps the `observaai` package modules (`pipeline`, `artifacts`, `provisioning`, `github`, `commands`).
- `adapters/review_agent_adapter.py` wraps `pr-review-rag-agent/src/review_agent`.

Business logic stays in the existing products. The MCP layer adapts those entry points and returns structured JSON.

## Run

From the repository root:

```bash
python -m observaai.mcp_server.server
```

## Protocol

Send one JSON request per line and read one JSON response per line.

Supported methods:

- `initialize`
- `manifest/get`
- `tools/list`
- `tools/call`
- `ping`

## Example Requests

Initialize:

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}
```

List tools:

```json
{"jsonrpc":"2.0","id":2,"method":"tools/list","params":{}}
```

Analyze PR observability:

```json
{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"analyze_pr_observability","arguments":{"repo":"owner/repo","pr_number":42}}}
```

Generate artifact bundle:

```json
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"generate_dashboard_bundle","arguments":{"repo":"owner/repo","pr_number":42,"service_name":"checkout","mode":"artifact"}}}
```

Parse comment command:

```json
{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"parse_comment_command","arguments":{"comment_body":"/observaai bundle create demo"}}}
```

## Tools

- `analyze_pr_observability`
- `generate_dashboard_bundle`
- `provision_grafana_resources`
- `get_pr_details`
- `search_repo_context`
- `review_pr`
- `parse_comment_command`

## Notes

- `search_repo_context` and `review_pr` depend on the review-agent package and its environment configuration, including Gemini credentials.
- `get_pr_details`, `analyze_pr_observability`, and provisioning flows require GitHub access consistent with the existing ObservaAI scripts.
