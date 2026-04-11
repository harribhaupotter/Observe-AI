# Appendix A: Scenario Walkthrough with Sample Data

[← Back to Index](../README.md) | [Next: Judging Criteria →](./judging-criteria.md)

---

## Input Data

**alerts.csv:**
```csv
timestamp,alert_type,severity,service
1001,high_cpu,critical,checkout
1002,disk_full,warning,search
1003,api_failure,critical,payments
```

**workflows.csv:**
```csv
alert_type,action,priority
high_cpu,restart_service,1
disk_full,cleanup_logs,2
api_failure,switch_to_fallback,1
service_down,restart_and_notify,1
repeated_failure,escalate,1
```

**incidents.csv:**
```csv
incident_id,alert_type,action_taken,status
INC-001,high_cpu,restart_service,resolved
INC-002,disk_full,cleanup_logs,resolved
INC-003,api_failure,switch_to_fallback,pending
```

## Processing Flow

```
Alert 1001 (high_cpu, critical, checkout)
├── Workflow lookup: high_cpu → restart_service (priority 1)
├── AI enhancement: Check K8s pod CPU, identify root cause
├── Action: kubectl delete pod checkout-api-xxx
├── Verify: CPU normalized
└── Result: INC-001 → resolved

Alert 1002 (disk_full, warning, search)
├── Workflow lookup: disk_full → cleanup_logs (priority 2)
├── AI enhancement: Identify largest log files on search nodes
├── Action: Truncate old logs, rotate configuration
├── Verify: Disk usage < 80%
└── Result: INC-002 → resolved

Alert 1003 (api_failure, critical, payments)
├── Workflow lookup: api_failure → switch_to_fallback (priority 1)
├── AI enhancement: Diagnose upstream dependency failure
├── Action: Route traffic to fallback payment provider
├── Verify: Error rate dropping (monitored)
└── Result: INC-003 → pending (monitoring fallback)
```
