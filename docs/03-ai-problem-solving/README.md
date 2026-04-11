# 3. AI-Assisted Problem Solving Approach

[← Back to Index](../README.md) | [Prev: Solution Overview](../02-solution-overview/README.md) | [Next: System Architecture →](../04-system-architecture/README.md)

---

## 3.1 How AI Broke Down the Problem

The problem statement was iteratively decomposed using Claude AI as a design partner:

**Iteration 1 — Problem Decomposition:**
We prompted the AI to classify the problem into sub-domains:
- Alert ingestion & normalization
- Decision-making logic (rule-based vs. AI-driven)
- Action execution (safe automation)
- Feedback loops (learning from past incidents)

**Iteration 2 — Architecture Ideation:**
The AI was used to evaluate trade-offs between:
- Monolithic vs. microservice architecture → chose **modular monolith** for simplicity
- Rule engine vs. LLM reasoning → chose **hybrid** (deterministic rules + AI fallback)
- Full autonomy vs. human-in-the-loop → chose **three-mode system** (Plan/Approval/YOLO)

**Iteration 3 — Implementation Strategy:**
AI influenced the final design through:
- Suggesting MCP (Model Context Protocol) for tool integration instead of custom APIs
- Recommending Agno framework for structured LLM agent execution
- Proposing SSE (Server-Sent Events) for real-time log streaming instead of WebSockets
- Designing prompt templates that constrain AI output to actionable JSON

## 3.2 AI-Influenced Design Decisions

| Decision | AI's Influence | Outcome |
|----------|---------------|---------|
| Three execution modes | AI suggested graduated autonomy based on confidence scores | PLAN → APPROVAL → YOLO modes |
| MCP protocol adoption | AI identified MCP as the best way to give LLMs real infrastructure access | Kubernetes, GitHub, Grafana MCP servers |
| Hybrid resolution strategy | AI recommended deterministic rules for known patterns + LLM for novel incidents | `KubernetesResolver` + Claude fallback |
| Proactive + Reactive split | AI analysis showed 70% of incidents are preventable at PR time | Two-component architecture |
| Confidence scoring | AI designed a threshold system to prevent false positive actions | Actions require >70% confidence |

## 3.3 Prompt Engineering Strategy

```
Problem Statement (raw)
        ↓
AI-decomposed sub-problems
        ↓
Architecture options evaluated with AI
        ↓
Implementation prompts designed iteratively
        ↓
Code generation with AI + human review
        ↓
Testing prompts for edge cases
        ↓
Final validated design
```
