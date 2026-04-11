# 8. Workflow Automation Engine

[← Back to Index](../README.md) | [Prev: Data Model](../07-data-model/README.md) | [Next: Alert Detection →](../09-alert-detection/README.md)

---

## 8.1 Scenario Implementation

### Scenario 1: High CPU

```
Alert: CPU > 90%
┌─────────────────────────────────────────────────┐
│ 1. PagerDuty webhook fires                      │
│ 2. AI detects alert_type = "high_cpu"           │
│ 3. MCP fetches:                                 │
│    - Kubernetes pod CPU metrics                 │
│    - Grafana CPU trend (last 1h)                │
│    - Recent deployments (GitHub)                │
│ 4. AI analysis:                                 │
│    - Root cause: Memory leak after deploy v2.3  │
│    - Confidence: 85%                            │
│ 5. Action: Restart service                      │
│    - kubectl delete pod <affected-pod>          │
│    - Monitor rollout status                     │
│ 6. Post-action: Verify CPU normalized           │
│ 7. Status: Resolved                             │
└─────────────────────────────────────────────────┘
```

### Scenario 2: Disk Full

```
Alert: Disk usage > 95%
┌─────────────────────────────────────────────────┐
│ 1. Alert received                               │
│ 2. AI detects alert_type = "disk_full"          │
│ 3. MCP fetches:                                 │
│    - Kubernetes node disk usage                 │
│    - Pod volume mounts                          │
│    - Log file sizes                             │
│ 4. AI analysis:                                 │
│    - Root cause: Log rotation not configured    │
│    - Confidence: 92%                            │
│ 5. Action: Cleanup logs                         │
│    - Identify large log files                   │
│    - Truncate/archive old logs                  │
│    - Verify disk usage dropped                  │
│ 6. Status: Resolved + recommendation to fix     │
│    log rotation config                          │
└─────────────────────────────────────────────────┘
```

### Scenario 3: API Failure

```
Alert: API returns 500 errors
┌─────────────────────────────────────────────────┐
│ 1. Alert received                               │
│ 2. AI detects alert_type = "api_failure"        │
│ 3. MCP fetches:                                 │
│    - Pod logs (error stack traces)              │
│    - Grafana error rate metrics                 │
│    - Upstream dependency status                 │
│ 4. AI analysis:                                 │
│    - Root cause: Database connection pool       │
│      exhausted                                  │
│    - Confidence: 78%                            │
│ 5. Action: Switch to fallback                   │
│    - Enable read replica routing                │
│    - Restart primary connection pool            │
│    - Monitor error rate                         │
│ 6. Status: Resolved                             │
└─────────────────────────────────────────────────┘
```

### Scenario 4: Service Down

```
Alert: Health check fails
┌─────────────────────────────────────────────────┐
│ 1. Alert received                               │
│ 2. AI detects alert_type = "service_down"       │
│ 3. MCP fetches:                                 │
│    - Pod status (CrashLoopBackOff?)             │
│    - Recent events in namespace                 │
│    - Container exit codes                       │
│ 4. AI analysis:                                 │
│    - Root cause: OOM Kill (exit code 137)       │
│    - Confidence: 95%                            │
│ 5. Actions:                                     │
│    a) Restart pod                               │
│    b) Increase memory limits                    │
│    c) Notify team via Slack                     │
│ 6. Status: Resolved + notify                    │
└─────────────────────────────────────────────────┘
```

### Scenario 5: Repeated Failure (Escalation)

```
Alert: Same alert occurs after action
┌─────────────────────────────────────────────────┐
│ 1. Alert received (again)                       │
│ 2. AI detects: REPEATED ALERT                   │
│    - Same alert_type within 15-minute window    │
│    - Previous action already executed           │
│ 3. AI escalation logic:                         │
│    - Check incident history for this service    │
│    - Identify pattern: action failed to resolve │
│    - Confidence in original fix: LOW            │
│ 4. Actions:                                     │
│    a) Escalate to human on-call                 │
│    b) PagerDuty: Increase severity              │
│    c) Slack: @channel notification              │
│    d) Gather extended diagnostics               │
│ 5. Status: Escalated (pending human review)     │
└─────────────────────────────────────────────────┘
```

## 8.2 Workflow Decision Engine

```python
class WorkflowEngine:
    """Hybrid decision engine: deterministic rules + AI reasoning"""

    async def process_alert(self, alert: Alert) -> Resolution:
        # Step 1: Check deterministic rules first (fast, reliable)
        rule = self.lookup_workflow_rule(alert.alert_type)
        if rule and rule.confidence == "high":
            return self.execute_deterministic(rule)

        # Step 2: AI analysis for complex/unknown patterns
        context = await self.fetch_mcp_context(alert)
        analysis = await self.ai_agent.analyze(alert, context)

        # Step 3: Check for repeated failure (escalation)
        if self.is_repeated_failure(alert):
            return self.escalate(alert, analysis)

        # Step 4: Execute based on mode
        match self.settings.mode:
            case "plan":
                return self.report_only(analysis)
            case "approval":
                return self.request_approval(analysis)
            case "yolo":
                if analysis.confidence >= self.settings.threshold:
                    return await self.auto_execute(analysis)
                else:
                    return self.request_approval(analysis)
```

## 8.3 Alert-to-Action Mapping

| Alert Type | Deterministic Action | AI-Enhanced Action |
|------------|---------------------|-------------------|
| `high_cpu` | Restart service | Analyze root cause, restart + scale if needed |
| `disk_full` | Cleanup logs | Identify largest consumers, cleanup + recommend rotation |
| `api_failure` | Switch to fallback | Diagnose upstream, route to fallback + notify |
| `service_down` | Restart + notify | Check OOM/crash reason, restart + adjust limits |
| `pod_crash` | Delete pod | Analyze CrashLoopBackOff, fix config or rollback |
| `high_memory` | Alert only | Check for memory leaks, increase limits or restart |
| `deployment_failed` | Rollback | Analyze failure reason, rollback + block bad image |
| `repeated_failure` | Escalate | Full diagnostic bundle + page senior on-call |
