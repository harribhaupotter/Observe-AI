# AI-Driven Automation Workflows — Design Document

> End-to-end AI-powered incident management: Detection → Alert → Decision → Action → Resolution → Reporting

---

## Document Index

| # | Section | Description |
|---|---------|-------------|
| 01 | [Problem Statement & Analysis](./01-problem-statement/README.md) | Core problems, pain points, and goals |
| 02 | [Solution Overview](./02-solution-overview/README.md) | Two-component platform: ObservaAI + AutoResolve |
| 03 | [AI-Assisted Problem Solving](./03-ai-problem-solving/README.md) | How AI decomposed and influenced the design |
| 04 | [System Architecture](./04-system-architecture/README.md) | High-level architecture and end-to-end data flow |
| 05 | [AI Engineering & Tool Selection](./05-ai-engineering/README.md) | LLMs, MCP, Agno, prompt design, hallucination handling |
| 06 | [Technical Implementation](./06-technical-implementation/README.md) | Tech stacks, CLI commands, API endpoints |
| 07 | [Data Model & Schema](./07-data-model/README.md) | Input formats, PostgreSQL schema, entity relationships |
| 08 | [Workflow Automation Engine](./08-workflow-engine/README.md) | All 5 scenario implementations and decision engine |
| 09 | [Alert Detection & Mapping](./09-alert-detection/README.md) | Proactive + reactive detection, classification pipeline |
| 10 | [Incident Tracking & Resolution](./10-incident-tracking/README.md) | Lifecycle, resolution tracking, escalation logic |
| 11 | [Dashboard & Reporting](./11-dashboard-reporting/README.md) | Real-time dashboard, auto-generated dashboards, reports |
| 12 | [Security Considerations](./12-security/README.md) | Auth, encryption, safe automation, OWASP |
| 13 | [Deployment & Infrastructure](./13-deployment/README.md) | Docker, Kubernetes, CI/CD, monitoring stack |
| 14 | [Business Impact & Scalability](./14-business-impact/README.md) | Metrics, cost savings, scalability, adoption |
| 15 | [User Experience Design](./15-user-experience/README.md) | Pages, UX decisions, onboarding flow |
| 16 | [Project Structure & Codebase Layout](./16-project-structure/README.md) | Full folder-wise directory trees for both components |
| 17 | [Innovation & Differentiators](./17-innovation/README.md) | What makes this unique vs. industry solutions |
| 18 | [Future Roadmap](./18-roadmap/README.md) | Three-phase growth plan |
| 19 | [MCP Architecture — How AI Talks to Infrastructure](./19-mcp-architecture/README.md) | MCP protocol, server spawning, tool execution, security, full flow diagrams |

### Appendix

| Doc | Description |
|-----|-------------|
| [Scenario Walkthrough](./appendix/scenario-walkthrough.md) | Sample data processing walkthrough |
| [Judging Criteria Alignment](./appendix/judging-criteria.md) | How the solution maps to each evaluation criterion |

---

### Quick Links

- **Full combined document**: [DESIGN_DOCUMENT.md](../DESIGN_DOCUMENT.md)
- **MCP deep-dive (how AI runs kubectl)**: [19-mcp-architecture/README.md](./19-mcp-architecture/README.md)
- **ObservaAI codebase layout**: [16-project-structure/README.md#observaai](./16-project-structure/README.md#161-observaai--directory-structure)
- **AutoResolve codebase layout**: [16-project-structure/README.md#autoresolve](./16-project-structure/README.md#162-autoresolve--directory-structure)
