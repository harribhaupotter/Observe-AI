import io
import json
import unittest
from unittest import mock

from observaai.mcp_server import tools
from observaai.mcp_server.server import MCPServer, serve


class MCPToolsTests(unittest.TestCase):
    def test_build_manifest_includes_expected_tools(self):
        manifest = tools.build_manifest().to_dict()

        self.assertEqual(manifest["name"], "observaai-mcp")
        tool_names = {tool["name"] for tool in manifest["tools"]}
        self.assertIn("analyze_pr_observability", tool_names)
        self.assertIn("generate_dashboard_bundle", tool_names)
        self.assertIn("review_pr", tool_names)
        self.assertIn("parse_comment_command", tool_names)
        parse_tool = next(tool for tool in manifest["tools"] if tool["name"] == "parse_comment_command")
        self.assertIn("inputSchema", parse_tool)

    def test_parse_comment_command_tool_handler_uses_existing_logic(self):
        result = tools.call_tool(
            "parse_comment_command",
            {"comment_body": "/observaai bundle create demo"},
        )

        self.assertIn("structuredContent", result)
        self.assertFalse(result.get("isError", False))
        self.assertTrue(result["structuredContent"]["is_supported"])
        self.assertTrue(result["structuredContent"]["commands"]["bundle"])
        self.assertEqual(result["structuredContent"]["commands"]["requested_mode"], "demo")

    def test_generate_dashboard_bundle_tool_handler_delegates_to_adapter(self):
        with mock.patch(
            "observaai.mcp_server.adapters.observaai_adapter.generate_dashboard_bundle",
            return_value={"artifact_paths": {"dashboard": "x"}},
        ) as patched:
            result = tools.call_tool(
                "generate_dashboard_bundle",
                {"repo": "owner/repo", "pr_number": 5, "mode": "artifact"},
            )

        patched.assert_called_once_with(
            repo="owner/repo",
            pr_number=5,
            service_name=None,
            mode="artifact",
        )
        self.assertEqual(result["structuredContent"]["artifact_paths"]["dashboard"], "x")


class MCPServerTests(unittest.TestCase):
    def test_handle_request_returns_mcp_initialize_shape(self):
        server = MCPServer()

        response = server.handle_request(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-11-25"},
            }
        )

        self.assertEqual(response["id"], 1)
        self.assertEqual(response["result"]["serverInfo"]["name"], "observaai-mcp")
        self.assertEqual(response["result"]["protocolVersion"], "2025-11-25")
        self.assertIn("tools", response["result"]["capabilities"])

    def test_tools_list_returns_named_tools_object(self):
        server = MCPServer()

        response = server.handle_request(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
        )

        self.assertIn("tools", response["result"])
        self.assertTrue(any(tool["name"] == "parse_comment_command" for tool in response["result"]["tools"]))

    def test_resources_and_prompts_list_return_empty_payloads(self):
        server = MCPServer()

        resources_response = server.handle_request(
            {"jsonrpc": "2.0", "id": 3, "method": "resources/list", "params": {}}
        )
        templates_response = server.handle_request(
            {"jsonrpc": "2.0", "id": 4, "method": "resources/templates/list", "params": {}}
        )
        prompts_response = server.handle_request(
            {"jsonrpc": "2.0", "id": 5, "method": "prompts/list", "params": {}}
        )

        self.assertEqual(resources_response["result"], {"resources": []})
        self.assertEqual(templates_response["result"], {"resourceTemplates": []})
        self.assertEqual(prompts_response["result"], {"prompts": []})

    def test_initialized_notification_returns_no_response(self):
        server = MCPServer()

        response = server.handle_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}}
        )

        self.assertIsNone(response)

    def test_serve_round_trips_single_request(self):
        reader = io.StringIO(
            '{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"parse_comment_command","arguments":{"comment_body":"/observaai plan"}}}\n'
        )
        writer = io.StringIO()

        exit_code = serve(reader=reader, writer=writer)

        self.assertEqual(exit_code, 0)
        response = json.loads(writer.getvalue().strip())
        self.assertEqual(response["id"], 7)
        self.assertTrue(response["result"]["structuredContent"]["commands"]["plan"])


if __name__ == "__main__":
    unittest.main()
