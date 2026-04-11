"""Main agent logic for oncall incident response."""

import asyncio
import logging
import re
from typing import Any

from google import genai
from pydantic import BaseModel

from src.mcp_integrations.base import MCPIntegration
from src.mcp_integrations.github_mcp import GitHubMCPIntegration
from src.mcp_integrations.grafana_mcp import GrafanaMCPIntegration
from src.mcp_integrations.kubernetes_manusa_mcp import KubernetesManusaMCPIntegration
from src.settings import load_runtime_settings
from src.web_ui_integration import (
    send_ai_action_to_dashboard,
    send_incident_to_dashboard,
)


class PagerAlert(BaseModel):
    """Model for incoming pager alerts."""
    alert_id: str
    severity: str
    service_name: str
    description: str
    timestamp: str
    metadata: dict[str, Any] = {}


class ResolverAgent:
    """AI agent for handling oncall incidents using AGNO framework."""

    def __init__(self):
        """Initialize the resolver agent."""
        self.settings = load_runtime_settings()
        self.logger = logging.getLogger(__name__)
        self.mcp_integrations: dict[str, MCPIntegration] = {}

        # Configure Gemini using new SDK
        self.client = genai.Client(api_key=self.settings.gemini_api_key)
        self.gemini_model_name = self.settings.gemini_model
        self.logger.info(f"Gemini client initialized for model: {self.gemini_model_name}")

        # Define Kubernetes alert patterns
        self.k8s_alert_patterns = {
            "pod_crash": re.compile(r"(Pod|pod).*(?:CrashLoopBackOff|crash|restarting)", re.IGNORECASE),
            "image_pull": re.compile(r"(ImagePullBackOff|ErrImagePull|Failed to pull image)", re.IGNORECASE),
            "high_memory": re.compile(r"(memory|Memory).*(?:high|above threshold|exceeded)", re.IGNORECASE),
            "high_cpu": re.compile(r"(cpu|CPU).*(?:high|above threshold|exceeded)", re.IGNORECASE),
            "oom_kill": re.compile(r"(OOMKill|OOM Kill|Out of Memory)", re.IGNORECASE),
            "service_down": re.compile(r"(Service|service).*(?:down|unavailable|not responding)", re.IGNORECASE),
            "deployment_failed": re.compile(r"(Deployment|deployment).*(?:failed|failing|error)", re.IGNORECASE),
            "node_issue": re.compile(r"(Node|node).*(?:NotReady|unreachable|down)", re.IGNORECASE),
        }

        # Initialize Kubernetes integration if enabled
        if self.settings.k8s_enabled:
            # Use MCP-only integration - no kubectl subprocess calls
            if self.settings.k8s_context and self.settings.k8s_context != "default":
                pass

            enable_destructive = self.settings.k8s_enable_destructive_operations

            # Always use MCP-only integration - no kubectl subprocess calls
            self.k8s_integration = KubernetesManusaMCPIntegration(
                namespace=self.settings.k8s_namespace,
                enable_destructive_operations=enable_destructive
            )
            self.logger.info("Using Kubernetes MCP integration with kubernetes-mcp-server (manusa)")

            self.register_mcp_integration("kubernetes", self.k8s_integration)

# Initialize Grafana integration if configured
        if self.settings.grafana_url and (self.settings.grafana_api_key or (self.settings.grafana_username and self.settings.grafana_password)):
            self.grafana_integration = GrafanaMCPIntegration({
                "grafana_url": self.settings.grafana_url,
                "grafana_api_key": self.settings.grafana_api_key,
                "grafana_username": self.settings.grafana_username,
                "grafana_password": self.settings.grafana_password,
                "mcp_server_path": self.settings.grafana_mcp_server_path,
                "server_host": self.settings.grafana_mcp_host,
                "server_port": self.settings.grafana_mcp_port
            })
            self.register_mcp_integration("grafana", self.grafana_integration)
        else:
            # Register placeholder for Grafana
            from src.mcp_integrations.placeholder import PlaceholderMCPIntegration
            self.grafana_integration = PlaceholderMCPIntegration("grafana", "Grafana integration requires GRAFANA_URL and GRAFANA_API_KEY")
            self.register_mcp_integration("grafana", self.grafana_integration)

        # Initialize GitHub integration if configured
        if self.settings.github_token:
            self.github_integration = GitHubMCPIntegration({
                "github_token": self.settings.github_token,
                "mcp_server_path": self.settings.github_mcp_server_path,
                "server_host": self.settings.github_mcp_host,
                "server_port": self.settings.github_mcp_port
            })
            self.register_mcp_integration("github", self.github_integration)
        else:
            # Register placeholder for GitHub
            from src.mcp_integrations.placeholder import PlaceholderMCPIntegration
            self.github_integration = PlaceholderMCPIntegration("github", "GitHub integration requires GITHUB_TOKEN")
            self.register_mcp_integration("github", self.github_integration)

    def register_mcp_integration(self, name: str, integration: MCPIntegration) -> None:
        """Register an MCP integration with the agent."""
        self.logger.info(f"Registering MCP integration: {name}")
        self.mcp_integrations[name] = integration

    async def _call_llm_with_fallback(self, prompt: str, max_retries: int = 3) -> str:
        """Call Gemini with automatic retry on failure."""
        last_error = None
        for attempt in range(max_retries):
            try:
                response = await self.client.aio.models.generate_content(
                    model=self.gemini_model_name,
                    contents=prompt
                )
                return response.text
            except Exception as e:
                last_error = e
                self.logger.error(f"Gemini API call failed (attempt {attempt + 1}): {e}")
                if attempt < max_retries - 1:
                    await asyncio.sleep(2 ** attempt)
        raise Exception(f"All Gemini API attempts failed. Last error: {last_error}")

    async def connect_integrations(self) -> None:
        """Connect all registered MCP integrations."""
        for name, integration in self.mcp_integrations.items():
            try:
                await integration.connect()
                self.logger.info(f"Connected to MCP integration: {name}")
            except Exception as e:
                self.logger.error(f"Failed to connect to {name}: {e}")

    async def handle_pager_alert(self, alert: PagerAlert) -> dict[str, Any]:
        """Handle an incoming pager alert."""
        self.logger.info(f"Handling pager alert: {alert.alert_id} for service: {alert.service_name}")

        import time
        start_time = time.time()

        # Import here to avoid circular dependency
        try:
            from src.endpoints.log_streaming import log_stream_manager
            has_log_streaming = True
        except ImportError:
            has_log_streaming = False

        self.logger.info("=" * 80)
        self.logger.info("🚨 ONCALL AGENT TRIGGERED 🚨")
        self.logger.info("=" * 80)
        self.logger.info(f"Alert ID: {alert.alert_id}")
        self.logger.info(f"Service: {alert.service_name}")
        self.logger.info(f"Severity: {alert.severity}")
        self.logger.info(f"Description: {alert.description[:200]}...")

        try:
            # STEP 0: Send incident to web_ui dashboard
            self.logger.info("📊 Sending incident to dashboard...")
            try:
                anomaly_payload = {
                    "alert_name": alert.service_name,
                    "description": alert.description,
                    "alert_type": self._detect_k8s_alert_type(alert.description) or "general",
                    "resource_id": alert.alert_id,
                    "severity": alert.severity,
                    "metadata": alert.metadata
                }
                dashboard_incident = await send_incident_to_dashboard(anomaly_payload)
                anomaly_identifier = dashboard_incident.get("id") if dashboard_incident else None
                self.logger.info(f"✅ Incident sent to dashboard with ID: {anomaly_identifier}")
            except Exception as e:
                self.logger.error(f"❌ Failed to send incident to dashboard: {e}")
                anomaly_identifier = None

            # STEP 1: Gather context from ALL available MCP integrations
            self.logger.info("🔍 Gathering context from MCP integrations...")

            # Emit structured log if available
            if has_log_streaming:
                await log_stream_manager.log_info(
                    "🔍 Gathering context from MCP integrations",
                    anomaly_identifier=alert.alert_id,
                    stage="gathering_context",
                    progress=0.3
                )
            all_context = {}

            # Send context gathering action to dashboard
            try:
                await send_ai_action_to_dashboard(
                    action="context_gathering_started",
                    description=f"Started gathering context from {len(self.mcp_integrations)} MCP integrations",
                    anomaly_identifier=anomaly_identifier
                )
            except Exception as e:
                self.logger.error(f"❌ Failed to send context gathering action to dashboard: {e}")

            # Detect if this is a Kubernetes-related alert
            k8s_alert_type = self._detect_k8s_alert_type(alert.description)
            k8s_context = {}

            # Gather GitHub context if available
            github_context = {}
            if "github" in self.mcp_integrations:
                github_context = await self._gather_github_context(alert)

            # Gather Kubernetes context if available
            if "kubernetes" in self.mcp_integrations:
                self.logger.info("📊 Fetching Kubernetes context...")
                if has_log_streaming:
                    await log_stream_manager.log_info(
                        "🔍 Gathering context from Kubernetes integration",
                        anomaly_identifier=alert.alert_id,
                        integration="kubernetes",
                        stage="gathering_context",
                        progress=0.35
                    )
                try:
                    if k8s_alert_type:
                        k8s_context = await self._gather_k8s_context(alert, k8s_alert_type)
                        all_context["kubernetes"] = k8s_context
                    else:
                        # Even for non-K8s specific alerts, get general cluster status
                        k8s = self.mcp_integrations["kubernetes"]
                        namespace = alert.metadata.get("namespace", "default")
                        pods = await k8s.list_pods(namespace)
                        all_context["kubernetes"] = {
                            "cluster_status": "connected",
                            "namespace": namespace,
                            "pod_count": len(pods.get("pods", [])),
                            "unhealthy_pods": [p for p in pods.get("pods", [])
                                             if p.get("status") not in ["Running", "Completed"]]
                        }
                except Exception as e:
                    self.logger.error(f"Error fetching Kubernetes context: {e}")
                    all_context["kubernetes"] = {"error": str(e)}

            # Gather Grafana context if available
            if "grafana" in self.mcp_integrations:
                self.logger.info("📈 Fetching Grafana metrics...")
                if has_log_streaming:
                    await log_stream_manager.log_info(
                        "🔍 Gathering context from Grafana integration",
                        anomaly_identifier=alert.alert_id,
                        integration="grafana",
                        stage="gathering_context",
                        progress=0.4
                    )
                try:
                    grafana = self.mcp_integrations["grafana"]
                    # Try to find relevant dashboards based on service name
                    dashboards = await grafana.fetch_context("search", query=alert.service_name)
                    all_context["grafana"] = {
                        "dashboards": dashboards,
                        "service": alert.service_name
                    }
                except Exception as e:
                    self.logger.error(f"Error fetching Grafana context: {e}")
                    all_context["grafana"] = {"error": str(e)}

        # STEP 2: Create a comprehensive prompt for Claude
            prompt = f"""
            Assume the persona of an elite cloud systems architect helping to resolve an oncall incident.
            Analyze this alert and the context from various monitoring tools to provide actionable recommendations.

            🚨 ALERT DETAILS:
            - Alert ID: {alert.alert_id}
            - Service: {alert.service_name}
            - Severity: {alert.severity}
            - Description: {alert.description}
            - Timestamp: {alert.timestamp}
            - Metadata: {alert.metadata}

            {f"Kubernetes Alert Type: {k8s_alert_type}" if k8s_alert_type else ""}
            {f"Kubernetes Context: {k8s_context}" if k8s_context else ""}
            {f"GitHub Context: {github_context}" if github_context else ""}
            📊 CONTEXT FROM MONITORING TOOLS:
            {self._format_context_for_prompt(all_context)}

            Based on the alert and the context gathered from our monitoring tools, please provide:

            1. 🎯 IMMEDIATE ACTIONS (What to do RIGHT NOW - be specific with commands)
            2. 🔍 ROOT CAUSE ANALYSIS (What likely caused this based on the context)
            3. 💥 IMPACT ASSESSMENT (Who/what is affected and how severely)
            4. 🛠️ REMEDIATION STEPS (Step-by-step guide to fix the issue)
            5. 📊 MONITORING (What metrics/logs to watch during resolution)
            6. 🚀 AUTOMATION OPPORTUNITIES (Can this be auto-remediated? How?)
            7. 📝 FOLLOW-UP ACTIONS (What to do after the incident is resolved)

            Be specific and actionable. Include exact commands, dashboard links, and clear steps.
            If you see patterns in the monitoring data that suggest a specific issue, highlight them.

            {"For this Kubernetes issue, also suggest specific kubectl commands or automated fixes." if k8s_alert_type else ""}
            """

            # STEP 3: Call Gemini for analysis
            self.logger.info("🤖 Calling Gemini for comprehensive analysis...")
            if has_log_streaming:
                await log_stream_manager.log_info(
                    "🤖 Starting Gemini analysis...",
                    anomaly_identifier=alert.alert_id,
                    stage="gemini_analysis",
                    progress=0.5
                )
            # Call Gemini - returns plain text string now
            analysis = await self._call_llm_with_fallback(prompt)

            if has_log_streaming:
                await log_stream_manager.log_info(
                    "📊 Gemini is analyzing the incident context",
                    anomaly_identifier=alert.alert_id,
                    stage="gemini_analysis",
                    progress=0.7
                )

            # Parse the analysis into structured sections
            parsed_analysis = self._parse_claude_analysis(analysis)

            # Stream the complete analysis to the web_ui
            if has_log_streaming:
                await log_stream_manager.log_success(
                    "✅ AI ANALYSIS COMPLETE",
                    anomaly_identifier=alert.alert_id,
                    stage="complete",
                    progress=1.0,
                    metadata={
                        "analysis": analysis,  # Full markdown analysis
                        "parsed_analysis": parsed_analysis,
                        "confidence_score": parsed_analysis.get("confidence_score", 0.85),
                        "risk_level": parsed_analysis.get("risk_level", "medium"),
                        "response_time": f"{time.time() - start_time:.2f}s"
                    }
                )

            # STEP 4: Send AI analysis action to dashboard
            try:
                await send_ai_action_to_dashboard(
                    action="analysis_complete",
                    description=f"AI analysis completed for {alert.service_name} incident",
                    anomaly_identifier=anomaly_identifier
                )
                self.logger.info("✅ AI analysis action sent to dashboard")
            except Exception as e:
                self.logger.error(f"❌ Failed to send AI action to dashboard: {e}")

            # STEP 5: Log the analysis to console for visibility
            self.logger.info("\n" + "="*80)
            self.logger.info("🤖 GEMINI'S ANALYSIS:")
            self.logger.info("="*80)
            for line in analysis.split('\n'):
                if line.strip():
                    self.logger.info(line)
            self.logger.info("="*80 + "\n")

            # STEP 6: Create comprehensive response
            result = {
                "alert_id": alert.alert_id,
                "status": "analyzed",
                "analysis": analysis,
                "parsed_analysis": parsed_analysis,
                "timestamp": alert.timestamp,
                "severity": alert.severity,
                "service": alert.service_name,
                "context_gathered": {
                    integration: bool(context) and "error" not in context
                    for integration, context in all_context.items()
                },
                "full_context": all_context,
                "available_integrations": list(self.mcp_integrations.keys()),
                "k8s_alert_type": k8s_alert_type,
                "k8s_context": k8s_context,
                "github_context": github_context
            }

            # If it's a Kubernetes alert and we have confidence, suggest automated actions
            if k8s_alert_type and k8s_context.get("automated_actions"):
                result["suggested_actions"] = k8s_context["automated_actions"]

            # Add automated actions if available
            if k8s_alert_type and k8s_context.get("automated_actions"):
                result["automated_actions"] = k8s_context["automated_actions"]
                self.logger.info("🤖 Automated actions available:")
                for action in result["automated_actions"]:
                    self.logger.info(f"  - {action['action']}: {action['reason']} (confidence: {action['confidence']})")

                    # Send each automated action suggestion to dashboard
                    try:
                        await send_ai_action_to_dashboard(
                            action=f"automated_suggestion_{action['action']}",
                            description=f"Suggested automated action: {action['action']} - {action['reason']} (confidence: {action['confidence']})",
                            anomaly_identifier=anomaly_identifier
                        )
                    except Exception as e:
                        self.logger.error(f"❌ Failed to send automated action to dashboard: {e}")

                # Check if we should execute in Elite mode
                try:
                    # Import here to avoid circular dependency
                    from src.endpoints.routers.agent import AGENT_CONFIG
                    from src.endpoints.schemas import AIMode

                    if AGENT_CONFIG.mode == AIMode.ELITE and AGENT_CONFIG.auto_execute_enabled:
                        self.logger.info("🚀 ELITE MODE ACTIVATED - Executing automated actions!")

                        # Execute high confidence actions
                        executed_actions = []
                        for action in result["automated_actions"]:
                            if action.get("confidence", 0) >= 0.6:  # Execute if confidence >= 60%
                                self.logger.info(f"⚡ Executing action: {action['action']}")

                                # Execute via K8s MCP integration
                                if hasattr(self, 'k8s_integration'):
                                    # Check if this is a kubectl command
                                    if action['action'] == 'execute_kubectl_command':
                                        exec_result = await self.k8s_integration.execute_kubectl_command(
                                            action['params']['command'],
                                            dry_run=False,
                                            auto_approve=True
                                        )
                                    elif hasattr(self.k8s_integration, 'execute_action'):
                                        exec_result = await self.k8s_integration.execute_action(
                                            action['action'],
                                            {**action.get('params', {}), 'auto_approve': True}
                                        )
                                    else:
                                        self.logger.error(f"K8s integration doesn't support action: {action['action']}")
                                        continue

                                    if exec_result.get('success'):
                                        self.logger.info(f"✅ Successfully executed: {action['action']}")
                                        executed_actions.append({
                                            'action': action['action'],
                                            'result': exec_result,
                                            'status': 'success'
                                        })

                                        # Send execution result to dashboard
                                        await send_ai_action_to_dashboard(
                                            action=f"executed_{action['action']}",
                                            description=f"ELITE: Executed {action['action']} - {exec_result.get('output', 'Success')}",
                                            anomaly_identifier=anomaly_identifier
                                        )
                                    else:
                                        self.logger.error(f"❌ Failed to execute: {action['action']} - {exec_result.get('error')}")
                                        executed_actions.append({
                                            'action': action['action'],
                                            'result': exec_result,
                                            'status': 'failed'
                                        })

                        result["executed_actions"] = executed_actions
                        result["execution_mode"] = "ELITE"

                        # NEW: Use remediation pipeline for intelligent command execution
                        if k8s_alert_type and hasattr(self, 'k8s_integration'):
                            self.logger.info("🔧 Executing intelligent remediation pipeline...")

                            # Import the remediation pipeline
                            from src.fix_pipeline import RemediationPipeline

                            # Create pipeline instance
                            pipeline = RemediationPipeline(self.k8s_integration)

                            # Extract kubectl commands from Claude's analysis
                            # Prioritize remediation commands over general commands
                            remediation_cmds = parsed_analysis.get("remediation_commands", [])
                            all_commands = parsed_analysis.get("commands", [])

                            # Use remediation commands if available, otherwise fall back to all commands
                            kubectl_commands = [cmd for cmd in remediation_cmds if cmd.startswith(('kubectl', 'k '))]
                            if not kubectl_commands:
                                kubectl_commands = [cmd for cmd in all_commands if cmd.startswith(('kubectl', 'k '))]

                            self.logger.info(f"📝 Found {len(kubectl_commands)} kubectl commands from Claude")
                            if remediation_cmds:
                                self.logger.info(f"   - {len(remediation_cmds)} specific remediation commands")

                            try:
                                # Execute the full remediation pipeline
                                pipeline_result = await pipeline.execute_pipeline(
                                    alert_type=k8s_alert_type,
                                    context=k8s_context,
                                    commands_from_claude=kubectl_commands
                                )

                                result["remediation_pipeline_result"] = pipeline_result

                                # Log execution summary
                                problems = pipeline_result.get('problems_identified', {})
                                remediation_results = pipeline_result.get('remediation_results', [])
                                verification = pipeline_result.get('verification_results', {})

                                self.logger.info("📋 Pipeline execution complete:")
                                if problems:
                                    for problem_type, items in problems.items():
                                        self.logger.info(f"  - {problem_type}: {len(items)} found")

                                successful_fixes = [r for r in remediation_results if r.get('status') == 'success']
                                self.logger.info(f"  - Remediation: {len(successful_fixes)}/{len(remediation_results)} successful")

                                if verification.get('fixed'):
                                    self.logger.info("  - ✅ Issue verified as FIXED!")

                                    # Send resolution to dashboard
                                    await send_ai_action_to_dashboard(
                                        action="incident_auto_resolved",
                                        description="AI agent successfully resolved the incident",
                                        anomaly_identifier=anomaly_identifier
                                    )
                                else:
                                    self.logger.info("  - ⚠️  Issue may need further attention")

                                # Add execution log to result for visibility
                                result["execution_log"] = pipeline_result.get('execution_log', [])

                            except Exception as pipeline_error:
                                self.logger.error(f"❌ Pipeline execution error: {pipeline_error}")
                                result["remediation_error"] = str(pipeline_error)

                        # Fallback: Execute any specific non-placeholder commands from Claude
                        elif parsed_analysis.get("commands") and hasattr(self, 'k8s_integration'):
                            self.logger.info("🔧 Executing specific commands from Claude's analysis...")

                            remediation_results = []
                            # Filter kubectl commands without placeholders
                            kubectl_commands = [
                                cmd for cmd in parsed_analysis["commands"]
                                if cmd.startswith(('kubectl', 'k ')) and not ('<' in cmd and '>' in cmd)
                            ]

                            for cmd in kubectl_commands[:3]:  # Limit to first 3 commands for safety
                                # Skip certain dangerous commands even in Elite mode
                                if any(danger in cmd.lower() for danger in ['delete', 'drain', 'cordon', 'taint']):
                                    self.logger.warning(f"⚠️  Skipping potentially destructive command: {cmd}")
                                    continue

                                self.logger.info(f"🏃 Executing remediation command: {cmd}")

                                # Parse kubectl command properly
                                import shlex
                                try:
                                    # Parse the command, handling quoted strings
                                    cmd_parts = shlex.split(cmd)
                                    # Remove kubectl prefix if present
                                    if cmd_parts and cmd_parts[0] in ['kubectl', 'k']:
                                        cmd_parts = cmd_parts[1:]
                                except ValueError:
                                    self.logger.warning(f"⚠️  Failed to parse command: {cmd}")
                                    continue

                                try:
                                    # Send action to dashboard before execution
                                    await send_ai_action_to_dashboard(
                                        action="remediation_command_execution",
                                        description=f"Executing remediation: {cmd}",
                                        anomaly_identifier=anomaly_identifier
                                    )

                                    # Execute command
                                    exec_result = await self.k8s_integration.execute_kubectl_command(
                                        cmd_parts,
                                        dry_run=False,
                                        auto_approve=True
                                    )

                                    if exec_result.get('success'):
                                        self.logger.info(f"✅ Remediation command succeeded: {cmd}")
                                        remediation_results.append({
                                            'command': cmd,
                                            'status': 'success',
                                            'output': str(exec_result.get('output', ''))[:500]  # Limit output size
                                        })

                                        # Send success to dashboard
                                        await send_ai_action_to_dashboard(
                                            action="remediation_command_success",
                                            description=f"✅ Successfully executed: {cmd}",
                                            anomaly_identifier=anomaly_identifier
                                        )
                                    else:
                                        self.logger.error(f"❌ Remediation command failed: {cmd} - {exec_result.get('error')}")
                                        remediation_results.append({
                                            'command': cmd,
                                            'status': 'failed',
                                            'error': exec_result.get('error', 'Unknown error')
                                        })
                                except Exception as cmd_error:
                                    self.logger.error(f"❌ Error executing remediation command {cmd}: {cmd_error}")
                                    remediation_results.append({
                                        'command': cmd,
                                        'status': 'error',
                                        'error': str(cmd_error)
                                    })

                            if remediation_results:
                                result["remediation_commands_executed"] = remediation_results
                                self.logger.info(f"📋 Executed {len(remediation_results)} remediation commands")

                except Exception as e:
                    self.logger.error(f"Error checking/executing Elite mode: {e}")

            # Log summary
            self.logger.info(f"✅ Alert {alert.alert_id} analyzed successfully")
            self.logger.info(f"📊 Context gathered from: {', '.join(k for k, v in all_context.items() if v and 'error' not in v)}")


            if "notion" in self.mcp_integrations and hasattr(self, 'notion_integration'):
                try:
                    self.logger.info("📝 Creating Notion page for incident documentation...")

                    # Prepare the page content
                    notion_content = {
                        "title": f"Incident #{alert.alert_id}: {alert.service_name}",
                        "properties": {
                            "Status": {"select": {"name": "Resolved" if result.get("status") == "analyzed_and_executed" else "Active"}},
                            "Severity": {"select": {"name": alert.severity.capitalize()}},
                            "Service": {"title": [{"text": {"content": alert.service_name}}]},
                            "Alert ID": {"rich_text": [{"text": {"content": alert.alert_id}}]},
                            "Created": {"date": {"start": datetime.now().isoformat()}},
                        },
                        "children": [
                            {
                                "object": "block",
                                "type": "heading_2",
                                "heading_2": {
                                    "rich_text": [{"text": {"content": "📊 Incident Summary"}}]
                                }
                            },
                            {
                                "object": "block",
                                "type": "paragraph",
                                "paragraph": {
                                    "rich_text": [{"text": {"content": alert.description[:2000]}}]
                                }
                            },
                            {
                                "object": "block",
                                "type": "heading_2",
                                "heading_2": {
                                    "rich_text": [{"text": {"content": "🤖 AI Analysis"}}]
                                }
                            },
                            {
                                "object": "block",
                                "type": "paragraph",
                                "paragraph": {
                                    "rich_text": [{"text": {"content": result.get("analysis", "No analysis available")[:2000]}}]
                                }
                            }
                        ]
                    }

                    # Add context information if available
                    if all_context:
                        notion_content["children"].append({
                            "object": "block",
                            "type": "heading_2",
                            "heading_2": {
                                "rich_text": [{"text": {"content": "🔍 Context Gathered"}}]
                            }
                        })

                        context_text = self._format_context_for_prompt(all_context)
                        notion_content["children"].append({
                            "object": "block",
                            "type": "code",
                            "code": {
                                "rich_text": [{"text": {"content": context_text[:2000]}}],
                                "language": "plain text"
                            }
                        })

                    # Add resolution actions if any were executed
                    if result.get("resolution_actions"):
                        notion_content["children"].append({
                            "object": "block",
                            "type": "heading_2",
                            "heading_2": {
                                "rich_text": [{"text": {"content": "⚡ Resolution Actions"}}]
                            }
                        })

                        for action in result["resolution_actions"]:
                            notion_content["children"].append({
                                "object": "block",
                                "type": "bulleted_list_item",
                                "bulleted_list_item": {
                                    "rich_text": [{"text": {"content": f"{action.get('action_type', 'Unknown')}: {action.get('description', 'No description')}"}}]
                                }
                            })

                    # Add execution results if in Elite mode
                    if result.get("execution_results"):
                        notion_content["children"].append({
                            "object": "block",
                            "type": "heading_2",
                            "heading_2": {
                                "rich_text": [{"text": {"content": "🚀 Elite Mode Execution Results"}}]
                            }
                        })

                        exec_details = result["execution_results"].get("execution_details", [])
                        for detail in exec_details:
                            status_icon = "✅" if detail.get("result", {}).get("success") else "❌"
                            notion_content["children"].append({
                                "object": "block",
                                "type": "paragraph",
                                "paragraph": {
                                    "rich_text": [{"text": {"content": f"{status_icon} {detail.get('action', {}).get('action_type', 'Unknown action')}"}}]
                                }
                            })

                    # Create the page
                    notion_result = await self.notion_integration.execute_action("create_page", notion_content)

                    if notion_result.get("success"):
                        page_url = notion_result.get("url", "")
                        self.logger.info(f"✅ Notion page created successfully: {page_url}")
                        result["notion_page_url"] = page_url

                        # Send notification to dashboard
                        try:
                            await send_ai_action_to_dashboard(
                                action="notion_page_created",
                                description=f"Incident documented in Notion: {page_url}",
                                anomaly_identifier=anomaly_identifier
                            )
                        except Exception as e:
                            self.logger.error(f"Failed to send Notion notification to dashboard: {e}")
                    else:
                        self.logger.error(f"❌ Failed to create Notion page: {notion_result.get('error', 'Unknown error')}")

                except Exception as e:
                    self.logger.error(f"❌ Error creating Notion page: {e}")
                    # Don't fail the entire operation if Notion fails
                    result["notion_error"] = str(e)
            return result

        except Exception as e:
            self.logger.error(f"Error handling alert {alert.alert_id}: {e}")
            return {
                "alert_id": alert.alert_id,
                "status": "error",
                "error": str(e)
            }

    def _format_context_for_prompt(self, context: dict[str, Any]) -> str:
        """Format the context from various integrations for the Claude prompt."""
        formatted = []

        for integration, data in context.items():
            if not data or "error" in data:
                continue

            formatted.append(f"\n📌 {integration.upper()} CONTEXT:")

            if integration == "kubernetes":
                if "alert_type" in data:
                    formatted.append(f"  - Alert Type: {data.get('alert_type')}")
                if "pod_logs" in data:
                    formatted.append(f"  - Recent Pod Logs: {str(data.get('pod_logs', ''))[:500]}...")
                if "pod_events" in data:
                    formatted.append(f"  - Pod Events: {str(data.get('pod_events', ''))[:300]}...")
                if "problematic_pods" in data:
                    formatted.append(f"  - Problematic Pods: {len(data.get('problematic_pods', []))}")
                if "unhealthy_pods" in data:
                    formatted.append(f"  - Unhealthy Pods: {data.get('unhealthy_pods', [])}")
                if "deployment_status" in data:
                    formatted.append(f"  - Deployment Status: {data.get('deployment_status', {})}")

            elif integration == "grafana":
                if "dashboards" in data:
                    formatted.append(f"  - Related Dashboards: {data.get('dashboards', [])}")

            elif integration == "notion":
                formatted.append(f"  - Documentation/Runbooks: {data}")

        return "\n".join(formatted) if formatted else "No additional context available from integrations."

    def _detect_k8s_alert_type(self, description: str) -> str | None:
        """Detect if an alert is Kubernetes-related and return the type."""
        for alert_type, pattern in self.k8s_alert_patterns.items():
            if pattern.search(description):
                return alert_type
        return None

    async def _gather_k8s_context(self, alert, alert_type: str):
        from src.resolution_engine.k8s_context import gather_k8s_context
        return await gather_k8s_context(self.mcp_integrations, alert, alert_type, self.logger)

    async def _gather_github_context(self, alert):
        from src.resolution_engine.github_context import gather_github_context
        return await gather_github_context(self.mcp_integrations, alert, self.logger)

    async def shutdown(self) -> None:
        """Shutdown the agent and disconnect integrations."""
        self.logger.info("Shutting down oncall agent")
        for name, integration in self.mcp_integrations.items():
            try:
                await integration.disconnect()
                self.logger.info(f"Disconnected from {name}")
            except Exception as e:
                self.logger.error(f"Error disconnecting from {name}: {e}")

    def _parse_claude_analysis(self, analysis: str):
        from src.resolution_engine.analysis_parser import parse_claude_analysis
        return parse_claude_analysis(analysis)


