# 9. Alert Detection & Mapping

[← Back to Index](../README.md) | [Prev: Workflow Engine](../08-workflow-engine/README.md) | [Next: Incident Tracking →](../10-incident-tracking/README.md)

---

## 9.1 Proactive Detection (ObservaAI)

ObservaAI integrates into the CI/CD pipeline to **detect observability gaps before deployment**:

```
GitHub PR Created/Updated
        ↓
GitHub Actions triggers ObservaAI
        ↓
Fetch PR diff → Send to Claude AI
        ↓
AI analyzes for:
├── Missing logging statements
├── Untracked metrics (latency, error rates)
├── Missing health check endpoints
├── Absent tracing (OpenTelemetry spans)
└── No alerting for new failure modes
        ↓
Post inline PR comments with suggestions
        ↓
Auto-generate:
├── Grafana dashboard panels
├── Prometheus alert rules
└── Datadog monitors
```

## 9.2 Reactive Detection (AutoResolve)

```
PagerDuty Incident Triggered
        ↓
Webhook → POST /webhook/pagerduty
        ↓
HMAC-SHA256 signature verification
        ↓
Parse V3 payload → Extract:
├── incident_number
├── title
├── severity (critical/high/medium/low)
├── service (affected component)
├── urgency
└── escalation_policy
        ↓
Classify alert_type using AI:
├── Pattern matching (known types)
└── LLM classification (novel alerts)
        ↓
Route to appropriate workflow
```

## 9.3 Alert Classification Pipeline

```python
ALERT_PATTERNS = {
    "high_cpu":          ["cpu", "processor", "throttl"],
    "disk_full":         ["disk", "storage", "volume", "space"],
    "api_failure":       ["500", "error rate", "timeout", "api"],
    "service_down":      ["health check", "unreachable", "down"],
    "pod_crash":         ["crashloopbackoff", "oom", "exit code"],
    "high_memory":       ["memory", "oom", "heap"],
    "deployment_failed": ["deploy", "rollout", "image pull"],
}

def classify_alert(title: str, description: str) -> str:
    # 1. Try deterministic pattern matching
    for alert_type, keywords in ALERT_PATTERNS.items():
        if any(kw in (title + description).lower() for kw in keywords):
            return alert_type

    # 2. Fall back to AI classification
    return ai_classify(title, description)
```
