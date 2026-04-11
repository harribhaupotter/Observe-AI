# 7. Data Model & Schema

[← Back to Index](../README.md) | [Prev: Technical Implementation](../06-technical-implementation/README.md) | [Next: Workflow Engine →](../08-workflow-engine/README.md)

---

## 7.1 Input Data Formats

**Alerts (alerts.csv):**

| Column | Field | Type | Example |
|--------|-------|------|---------|
| timestamp | time | integer | 1001 |
| alert_type | type | string | high_cpu, disk_full, api_failure |
| severity | level | string | critical, warning, info |
| service | affected service | string | checkout, search, payments |

**Workflow Rules (workflows.csv):**

| Column | Field | Type | Example |
|--------|-------|------|---------|
| alert_type | alert type | string | high_cpu |
| action | action | string | restart_service |
| priority | execution order | integer | 1 |

**Incident Logs (incidents.csv):**

| Column | Field | Type | Example |
|--------|-------|------|---------|
| incident_id | id | string | INC-001 |
| alert_type | alert | string | high_cpu |
| action_taken | action | string | restart_service |
| status | resolved/pending | string | resolved |

## 7.2 Database Schema (PostgreSQL)

```sql
-- Core tables
CREATE TABLE users (
    id SERIAL PRIMARY KEY,
    email VARCHAR(255) UNIQUE NOT NULL,
    name VARCHAR(255),
    role VARCHAR(50) DEFAULT 'member',
    account_tier VARCHAR(50) DEFAULT 'free',
    alerts_used INTEGER DEFAULT 0,
    alerts_limit INTEGER DEFAULT 3,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE incidents (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    title VARCHAR(500) NOT NULL,
    description TEXT,
    severity VARCHAR(20) NOT NULL,          -- critical, high, medium, low
    status VARCHAR(20) DEFAULT 'open',      -- open, investigating, resolved, closed
    source VARCHAR(50),                     -- pagerduty, kubernetes, manual
    source_id VARCHAR(255),                 -- external incident ID
    alert_type VARCHAR(100),                -- high_cpu, disk_full, api_failure, etc.
    service VARCHAR(255),                   -- affected service name
    metadata JSONB,                         -- kubernetes pod, cluster, namespace
    created_at TIMESTAMP DEFAULT NOW(),
    resolved_at TIMESTAMP
);

CREATE TABLE ai_analysis (
    id SERIAL PRIMARY KEY,
    incident_id INTEGER REFERENCES incidents(id),
    summary TEXT,
    root_cause TEXT,
    impact TEXT,
    recommendation TEXT,
    confidence INTEGER,                     -- 0-100
    actions JSONB,                          -- array of remediation actions
    mode VARCHAR(20),                       -- plan, approval, yolo
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE ai_actions (
    id SERIAL PRIMARY KEY,
    incident_id INTEGER REFERENCES incidents(id),
    action_type VARCHAR(100),               -- restart_pod, scale_deployment, cleanup_logs
    parameters JSONB,
    status VARCHAR(20) DEFAULT 'pending',   -- pending, approved, executed, failed
    confidence INTEGER,
    executed_at TIMESTAMP,
    result JSONB
);

CREATE TABLE incident_logs (
    id SERIAL PRIMARY KEY,
    incident_id INTEGER REFERENCES incidents(id),
    message TEXT,
    log_type VARCHAR(50),                   -- info, action, error, escalation
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE agent_settings (
    user_id INTEGER REFERENCES users(id) PRIMARY KEY,
    mode VARCHAR(20) DEFAULT 'plan',        -- plan, approval, yolo
    confidence_threshold INTEGER DEFAULT 70,
    auto_execute_enabled BOOLEAN DEFAULT FALSE,
    destructive_ops_enabled BOOLEAN DEFAULT FALSE,
    dry_run_mode BOOLEAN DEFAULT FALSE,
    updated_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE integrations (
    id SERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    type VARCHAR(50),                       -- pagerduty, kubernetes, grafana, slack
    config JSONB,                           -- encrypted credentials
    enabled BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT NOW()
);

CREATE TABLE workflow_rules (
    id SERIAL PRIMARY KEY,
    alert_type VARCHAR(100),
    action VARCHAR(255),
    priority INTEGER,
    enabled BOOLEAN DEFAULT TRUE,
    conditions JSONB                        -- additional match conditions
);
```

## 7.3 Entity Relationships

```
User (1) ──── (N) Incidents
                    │
                    ├── (1) AI Analysis
                    ├── (N) AI Actions
                    └── (N) Incident Logs

User (1) ──── (1) Agent Settings
User (1) ──── (N) Integrations

Workflow Rules ──── Maps alert_type → action
```
