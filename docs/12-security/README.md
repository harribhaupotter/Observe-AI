# 12. Security Considerations

[← Back to Index](../README.md) | [Prev: Dashboard & Reporting](../11-dashboard-reporting/README.md) | [Next: Deployment →](../13-deployment/README.md)

---

## 12.1 Authentication & Authorization

| Layer | Mechanism |
|-------|-----------|
| Frontend Auth | Authentik reverse proxy (SSO) |
| API Auth | Header-based identity (X-Authentik-*) |
| Webhook Auth | HMAC-SHA256 signature verification |
| API Keys | Bcrypt-hashed, masked display, rate-limited |
| Kubernetes | RBAC with minimal permissions, read-only by default |

## 12.2 Data Protection

- **Credentials encrypted** in PostgreSQL using `cryptography` library
- **Secrets management** via Kubernetes Secrets (base64) and environment variables
- **No plaintext secrets** in logs or API responses
- **API key masking** — only last 4 characters visible in UI

## 12.3 Safe Automation

| Safety Measure | Implementation |
|----------------|---------------|
| Destructive ops disabled by default | `K8S_ENABLE_DESTRUCTIVE_OPERATIONS=false` |
| Confidence threshold | Actions below 70% require human approval |
| Dry-run mode | Test actions without execution |
| Approval gates | APPROVAL mode for production-critical services |
| Rate limiting | 100 req/min API, 30 req/min general |
| Audit trail | Every action logged with timestamp and result |
| Namespace isolation | Agent restricted to configured namespaces |

## 12.4 OWASP Considerations

- **Injection**: Parameterized queries via SQLAlchemy ORM
- **Authentication**: External SSO (Authentik), no custom auth
- **Sensitive Data**: Encrypted at rest, masked in transit
- **Security Misconfiguration**: Hardened Docker images (non-root, minimal base)
- **Logging**: Structured JSON logging, no secrets in logs
