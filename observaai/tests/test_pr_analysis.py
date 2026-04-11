import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from observaai.ci import pr_analysis


class PrAnalysisTests(unittest.TestCase):
    def test_detect_comment_commands_supports_legacy_and_new_commands(self):
        legacy = pr_analysis.detect_comment_commands("/create dashboard")
        self.assertTrue(legacy["dashboards"])
        self.assertFalse(legacy["alerts"])
        self.assertFalse(legacy["plan"])

        bundle = pr_analysis.detect_comment_commands("/observaai bundle create demo")
        self.assertTrue(bundle["dashboards"])
        self.assertTrue(bundle["alerts"])
        self.assertTrue(bundle["bundle"])
        self.assertEqual(bundle["requested_mode"], "demo")

    def test_should_ignore_comment_allows_observaai_plan(self):
        event = {
            "comment": {
                "body": "/observaai plan",
                "user": {"login": "arya"},
            }
        }
        self.assertFalse(pr_analysis.should_ignore_comment(event))

    def test_build_dashboard_payload_uses_richer_panel_fields(self):
        payload = pr_analysis.build_dashboard_payload(
            pr_number=17,
            service_name="checkout",
            folder_uid="observaai-pr-17",
            datasource={"uid": "prometheus", "type": "prometheus"},
            dashboards=[
                {
                    "title": "Latency",
                    "panel_type": "timeseries",
                    "promql": "histogram_quantile(0.95, rate(http_request_duration_seconds_bucket[5m]))",
                    "legend": "p95",
                    "unit": "s",
                    "description": "Tail latency",
                    "width": 18,
                    "height": 10,
                    "thresholds": [
                        {"color": "orange", "value": 0.5},
                        {"color": "red", "value": 1.0},
                    ],
                    "refresh": "15s",
                }
            ],
        )

        panel = payload["dashboard"]["panels"][0]
        self.assertEqual(payload["dashboard"]["refresh"], "15s")
        self.assertEqual(panel["gridPos"], {"h": 10, "w": 18, "x": 0, "y": 0})
        self.assertEqual(panel["fieldConfig"]["defaults"]["unit"], "s")
        self.assertEqual(panel["targets"][0]["legendFormat"], "p95")
        self.assertEqual(panel["description"], "Tail latency")

    def test_provision_grafana_resources_writes_artifacts_without_credentials(self):
        commands = {"dashboards": True, "alerts": True, "bundle": True, "plan": False, "requested_mode": ""}
        dashboards = [
            {
                "title": "Request Rate",
                "panel_type": "timeseries",
                "promql": "rate(service_requests_total[5m])",
            }
        ]
        alerts = [
            {
                "name": "HighErrorRate",
                "expr": "rate(service_requests_total{status=~\"5..\"}[5m]) > 0.05",
                "for": "5m",
                "severity": "warning",
                "summary": "High error rate",
            }
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            previous_cwd = os.getcwd()
            os.chdir(tmpdir)
            try:
                with mock.patch.dict(os.environ, {}, clear=True):
                    result = pr_analysis.provision_grafana_resources(
                        pr_number=42,
                        service_name="checkout",
                        commands=commands,
                        dashboards=dashboards,
                        alerts=alerts,
                    )
            finally:
                os.chdir(previous_cwd)

            self.assertEqual(result.mode, "artifact")
            self.assertTrue(any(path.endswith("dashboard.json") for path in result.artifact_paths))
            self.assertTrue(any(path.endswith("alerts.json") for path in result.artifact_paths))

            artifact_root = Path(tmpdir) / ".observaai" / "artifacts" / "pr-42"
            dashboard_payload = json.loads((artifact_root / "dashboard.json").read_text(encoding="utf-8"))
            alerts_payload = json.loads((artifact_root / "alerts.json").read_text(encoding="utf-8"))
            metadata_payload = json.loads((artifact_root / "metadata.json").read_text(encoding="utf-8"))

            self.assertEqual(dashboard_payload["dashboard"]["title"], "checkout PR 42 Overview")
            self.assertEqual(alerts_payload[0]["labels"]["source"], "observaai")
            self.assertEqual(metadata_payload["datasource"]["uid"], "prometheus")

    def test_fetch_pr_diff_falls_back_to_gh(self):
        response = mock.Mock()
        response.status_code = 404
        response.text = '{"message":"Not Found"}'

        with mock.patch("observaai.ci.pr_analysis.gh_request", return_value=response):
            with mock.patch("observaai.ci.pr_analysis.fetch_pr_diff_with_gh", return_value="diff --git a/x b/x"):
                diff = pr_analysis.fetch_pr_diff("owner/repo", 8, "")

        self.assertEqual(diff, "diff --git a/x b/x")

    def test_resolve_grafana_connection_uses_demo_defaults(self):
        with mock.patch.dict(os.environ, {"OBSERVAAI_MODE": "demo"}, clear=True):
            connection = pr_analysis.resolve_grafana_connection("demo")

        self.assertEqual(connection.url, "http://localhost:3001")
        self.assertEqual(connection.preferred_uid, "prometheus")
        self.assertEqual(connection.basic_auth, ("admin", "admin"))
        self.assertTrue(connection.is_configured)


if __name__ == "__main__":
    unittest.main()
