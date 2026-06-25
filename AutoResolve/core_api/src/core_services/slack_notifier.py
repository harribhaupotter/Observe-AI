"""Slack notifications for incident analyses (bot token or incoming webhook)."""

import httpx

from src.helpers import get_logger
from src.settings import load_runtime_settings

logger = get_logger(__name__)


class SlackNotifier:
    """Posts incident analyses to Slack."""

    def __init__(self):
        # Load config fresh each time to pick up env var changes
        config = load_runtime_settings()
        self.webhook_url = config.slack_webhook_url
        self.bot_token = config.slack_bot_token
        self.channel = config.slack_channel
        self.channel_id = config.slack_channel_id
        self.dashboard_url = config.dashboard_url.rstrip("/")
        self.enabled = config.slack_enabled and bool(self.webhook_url or self.bot_token)
        logger.info(f"SlackNotifier initialized - enabled: {self.enabled}, bot_token: {'set' if self.bot_token else 'not set'}, channel_id: {self.channel_id}")

    def _extract_concise_analysis(self, analysis: str) -> dict:
        """Extract cause, evidence, and fixes from verbose AI analysis."""
        import re

        result = {
            "cause": "",
            "evidence": "",
            "fixes": []
        }

        analysis_lower = analysis.lower()

        # Detect cause type
        if "oom" in analysis_lower or "out-of-memory" in analysis_lower or "out of memory" in analysis_lower:
            result["cause"] = "Out of Memory (OOM) - Pod exceeded memory limits"
        elif "crashloop" in analysis_lower:
            result["cause"] = "CrashLoopBackOff - Pod repeatedly crashing"
        elif "imagepull" in analysis_lower:
            result["cause"] = "ImagePullBackOff - Cannot pull container image"
        elif "cpu" in analysis_lower and "throttl" in analysis_lower:
            result["cause"] = "CPU Throttling - Pod hitting CPU limits"
        else:
            # Try to find a cause statement
            for line in analysis.split('\n'):
                if 'cause' in line.lower() and len(line) < 200:
                    result["cause"] = line.strip().lstrip('-*').strip()
                    break

        if not result["cause"]:
            result["cause"] = "Issue detected - see full analysis"

        # Extract kubectl commands as fixes
        kubectl_pattern = r'kubectl\s+[^\n`]+(?=[\n`]|$)'
        commands = re.findall(kubectl_pattern, analysis)

        # Clean up and dedupe commands
        seen = set()
        for cmd in commands[:3]:  # Max 3 commands
            cmd = cmd.strip().rstrip('`').strip()
            if cmd and cmd not in seen and len(cmd) < 150:
                seen.add(cmd)
                result["fixes"].append(cmd)

        # If no kubectl commands, try to find action items
        if not result["fixes"]:
            action_patterns = [
                r"increase.*memory",
                r"scale.*deployment",
                r"restart.*pod",
                r"check.*logs",
            ]
            for pattern in action_patterns:
                if re.search(pattern, analysis_lower):
                    result["fixes"].append(pattern.replace(".*", " ").title())

        return result

    async def post_incident_analysis(
        self,
        anomaly_identifier: str,
        title: str,
        severity: str,
        analysis: str,
        thread_ts: str | None = None,
    ) -> dict:
        """
        Post an incident analysis to Slack, optionally as a reply in an existing thread.

        Args:
            anomaly_identifier: Unique incident identifier
            title: Incident title
            severity: Incident severity (critical, high, medium, low)
            analysis: AI-generated analysis (markdown format)
            thread_ts: Optional thread timestamp to reply to

        Returns:
            Response dict with success status and thread_ts for follow-up messages
        """
        if not self.enabled:
            logger.warning("Slack notifications disabled - no credentials configured")
            return {"success": False, "error": "Slack not configured"}

        # Log current config for debugging
        logger.info(f"Slack config - bot_token: {'set' if self.bot_token else 'not set'}, channel_id: {self.channel_id}")

        # Extract concise info from verbose analysis
        extracted = self._extract_concise_analysis(analysis)

        # Build concise message
        fixes_text = ""
        if extracted["fixes"]:
            fixes_text = "\n".join([f"• `{fix}`" for fix in extracted["fixes"]])
        else:
            fixes_text = "• Check full analysis in dashboard"

        # Concise format for Slack
        report_url = f"{self.dashboard_url}/incidents/{anomaly_identifier}"
        message_text = f""":robot_face: *AI Analysis*

*Cause:* {extracted["cause"]}

*Recommended Fixes:*
{fixes_text}

<{report_url}|View Full Report>"""

        blocks = [
            {
                "type": "section",
                "text": {
                    "type": "mrkdwn",
                    "text": message_text
                }
            }
        ]

        payload = {"blocks": blocks}

        # Add thread_ts for threading
        if thread_ts:
            payload["thread_ts"] = thread_ts

        try:
            async with httpx.AsyncClient() as client:
                if self.bot_token and self.channel_id:
                    # Use bot token (preferred - supports threading properly)
                    payload["channel"] = self.channel_id
                    response = await client.post(
                        "https://slack.com/api/chat.postMessage",
                        json=payload,
                        headers={
                            "Content-Type": "application/json",
                            "Authorization": f"Bearer {self.bot_token}"
                        },
                        timeout=10.0
                    )

                    data = response.json()
                    if data.get("ok"):
                        reply_type = "thread reply" if thread_ts else "new message"
                        logger.info(f"Posted AI analysis to Slack as {reply_type} for {anomaly_identifier}")
                        return {
                            "success": True,
                            "thread_ts": data.get("ts"),
                            "channel": data.get("channel"),
                            "is_thread_reply": bool(thread_ts)
                        }
                    else:
                        logger.error(f"Slack API error: {data.get('error')}")
                        return {"success": False, "error": data.get("error")}

                elif self.webhook_url:
                    # Fallback to webhook (limited threading support)
                    response = await client.post(
                        self.webhook_url,
                        json=payload,
                        headers={"Content-Type": "application/json"},
                        timeout=10.0
                    )

                    if response.status_code == 200:
                        logger.info(f"Posted AI analysis to Slack via webhook for {anomaly_identifier}")
                        return {"success": True, "message": "Posted to Slack via webhook"}
                    else:
                        logger.error(f"Slack webhook error: {response.status_code} - {response.text}")
                        return {"success": False, "error": f"Slack error: {response.status_code}"}

        except httpx.TimeoutException:
            logger.error("Timeout posting to Slack")
            return {"success": False, "error": "Timeout"}
        except Exception as e:
            logger.error(f"Error posting to Slack: {e}")
            return {"success": False, "error": str(e)}

        return {"success": False, "error": "No Slack credentials configured"}


def get_slack_notifier() -> SlackNotifier:
    """Get a fresh Slack notifier instance with latest config."""
    return SlackNotifier()
