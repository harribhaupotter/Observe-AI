from __future__ import annotations

import json
import logging
import sys
from typing import Any, TextIO

from observaai.mcp_server.schemas import (
    JSONRPCError,
    JSONRPCRequest,
    JSONRPCResponse,
    SchemaValidationError,
)
from observaai.mcp_server.tools import (
    ToolNotFoundError,
    build_manifest,
    call_tool,
    list_tools,
)

logger = logging.getLogger(__name__)

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
INTERNAL_ERROR = -32603
TOOL_ERROR = -32000
MCP_PROTOCOL_VERSION = "2025-11-25"


class MCPServer:
    def __init__(self) -> None:
        self._manifest = build_manifest()

    def manifest(self) -> dict[str, Any]:
        return self._manifest.to_dict()

    def handle_request(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        try:
            request = JSONRPCRequest.from_dict(payload)
        except SchemaValidationError as exc:
            return JSONRPCResponse(
                request_id=payload.get("id") if isinstance(payload, dict) else None,
                error=JSONRPCError(code=INVALID_REQUEST, message=str(exc)),
            ).to_dict()

        try:
            result = self._dispatch(request)
            if request.request_id is None:
                return None
            return JSONRPCResponse(request_id=request.request_id, result=result).to_dict()
        except SchemaValidationError as exc:
            return JSONRPCResponse(
                request_id=request.request_id,
                error=JSONRPCError(code=INVALID_PARAMS, message=str(exc)),
            ).to_dict()
        except ToolNotFoundError as exc:
            return JSONRPCResponse(
                request_id=request.request_id,
                error=JSONRPCError(code=METHOD_NOT_FOUND, message=str(exc)),
            ).to_dict()
        except Exception as exc:  # pragma: no cover
            logger.exception("Unhandled MCP server error")
            return JSONRPCResponse(
                request_id=request.request_id,
                error=JSONRPCError(code=TOOL_ERROR, message=str(exc)),
            ).to_dict()

    def _dispatch(self, request: JSONRPCRequest) -> dict[str, Any] | list[dict[str, Any]] | str:
        if request.method == "initialize":
            client_protocol_version = request.params.get("protocolVersion")
            protocol_version = (
                client_protocol_version
                if isinstance(client_protocol_version, str) and client_protocol_version.strip()
                else MCP_PROTOCOL_VERSION
            )
            return {
                "protocolVersion": protocol_version,
                "capabilities": {
                    "resources": {},
                    "prompts": {
                        "listChanged": False,
                    },
                    "tools": {
                        "listChanged": False,
                    },
                },
                "serverInfo": {
                    "name": self._manifest.name,
                    "version": self._manifest.version,
                },
                "instructions": self._manifest.description,
            }
        if request.method == "notifications/initialized":
            return {}
        if request.method == "manifest/get":
            return self.manifest()
        if request.method == "resources/list":
            return {"resources": []}
        if request.method == "resources/templates/list":
            return {"resourceTemplates": []}
        if request.method == "prompts/list":
            return {"prompts": []}
        if request.method == "tools/list":
            return {"tools": list_tools()}
        if request.method == "tools/call":
            name = request.params.get("name")
            arguments = request.params.get("arguments", {})
            if not isinstance(name, str) or not name.strip():
                raise SchemaValidationError("tools/call requires a non-empty string name")
            return call_tool(name.strip(), arguments)
        if request.method == "ping":
            return "pong"
        raise ToolNotFoundError(f"Unknown method: {request.method}")


def serve(reader: TextIO = sys.stdin, writer: TextIO = sys.stdout) -> int:
    server = MCPServer()
    for raw_line in reader:
        line = raw_line.strip()
        if not line:
            continue
        response: dict[str, Any] | None
        try:
            payload = json.loads(line)
        except json.JSONDecodeError as exc:
            response = JSONRPCResponse(
                request_id=None,
                error=JSONRPCError(code=PARSE_ERROR, message=f"Invalid JSON: {exc}"),
            ).to_dict()
        else:
            response = server.handle_request(payload)
        if response is None:
            continue
        writer.write(json.dumps(response) + "\n")
        writer.flush()
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s - %(message)s")
    return serve()


if __name__ == "__main__":
    raise SystemExit(main())
