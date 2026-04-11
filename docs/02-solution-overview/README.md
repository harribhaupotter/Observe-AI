# 2. Solution Overview

[← Back to Index](../README.md) | [Prev: Problem Statement](../01-problem-statement/README.md) | [Next: AI Problem Solving →](../03-ai-problem-solving/README.md)

---

Our solution is a **two-component AI-powered platform** that delivers full-cycle automation:

## Component 1: ObservaAI — Intelligent Detection & Analysis Engine

A Go-based CLI and CI/CD integrated tool that uses Claude AI to:
- **Detect observability gaps** in code changes before they cause incidents
- **Auto-generate monitoring dashboards** (Grafana, Datadog, Amplitude)
- **Create alert rules** (Prometheus, Datadog) based on code analysis
- **Post AI-powered analysis** directly as PR review comments

> *Proactive: Catches issues before they reach production*

## Component 2: AutoResolve — AI-Driven Incident Response Platform

A full-stack web application (FastAPI + Next.js) that uses Claude AI with MCP integrations to:
- **Receive alerts** via PagerDuty webhooks in real-time
- **Analyze incidents** using AI with live infrastructure context (Kubernetes, Grafana)
- **Execute remediation** autonomously or with approval gates
- **Track incidents** end-to-end with status, actions, and reports

> *Reactive: Resolves incidents in seconds instead of hours*

## Combined Value Proposition

```
┌──────────────────────────────────────────────────────────────────┐
│                    PROACTIVE LAYER (ObservaAI)                   │
│                                                                  │
│   Code Change → AI Analysis → Dashboard Generation → Alert Rules │
│   "Prevent incidents before they happen"                         │
├──────────────────────────────────────────────────────────────────┤
│                    REACTIVE LAYER (AutoResolve)                   │
│                                                                  │
│   Alert → AI Decision → Action → Resolution → Report            │
│   "Resolve incidents in seconds, not hours"                      │
└──────────────────────────────────────────────────────────────────┘
```
