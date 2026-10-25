"""Gemini prompt construction and JSON extraction."""

from __future__ import annotations

import json
import re
import sys

import requests

from .config import DEFAULT_GEMINI_MODEL, DEFAULT_METRIC_PREFIX


def build_prompt(diff_snippet: str, service_name: str, metric_prefix: str, team_tags: str) -> str:
    return f"""
You are an observability expert. Analyze this PR diff for missing logs, metrics, and traces.
Return ONLY valid JSON with the schema below (no markdown, no commentary).

Schema:
{{
  \"gaps\": [{{\"file\":\"\",\"line\":0,\"type\":\"log|metric|trace\",\"message\":\"\",\"suggestion\":\"\"}}],
  \"dashboard_panels\": [
    {{
      \"title\":\"\",
      \"panel_type\":\"timeseries|stat|bargauge\",
      \"promql\":\"\",
      \"legend\":\"\",
      \"unit\":\"\",
      \"description\":\"\",
      \"width\":12,
      \"height\":8,
      \"thresholds\":[{{\"color\":\"red\",\"value\":1}}],
      \"refresh\":\"30s\"
    }}
  ],
  \"alert_rules\": [{{\"name\":\"\",\"expr\":\"\",\"for\":\"5m\",\"severity\":\"warning\",\"summary\":\"\"}}]
}}

Context:
- service_name: {service_name or "unknown"}
- metric_prefix: {metric_prefix or DEFAULT_METRIC_PREFIX}
- team_tags: {team_tags or "none"}

Requirements:
- Prefer Prometheus-compatible PromQL.
- Include request-rate, error-rate, and latency panels when the diff implies an HTTP service.
- Include business or queue/job panels if the diff suggests them.
- Set `unit`, `description`, and sensible `width` and `height`.
- Use concise, production-ready titles and alert summaries.

Diff:
{diff_snippet}
""".strip()


def extract_json(text: str) -> dict:
    text = text.strip()
    if text.startswith("{") and text.endswith("}"):
        return json.loads(text)
    # Try to locate first JSON object
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        return json.loads(m.group(0))
    raise ValueError("No JSON object found")


def _generate_content(api_base: str, model: str, api_key: str, prompt: str) -> requests.Response:
    url = f"{api_base}/models/{model}:generateContent"
    payload = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2},
    }
    return requests.post(url, json=payload, headers={"x-goog-api-key": api_key}, timeout=60)


def call_gemini(prompt: str, api_key: str, api_base: str, model: str) -> dict:
    if not api_key:
        return {}
    api_base = api_base or "https://generativelanguage.googleapis.com/v1beta"
    selected_model = model or DEFAULT_GEMINI_MODEL

    resp = _generate_content(api_base, selected_model, api_key, prompt)
    if resp.status_code == 404 and selected_model != DEFAULT_GEMINI_MODEL:
        print(
            f"Gemini model {selected_model!r} not found; retrying with {DEFAULT_GEMINI_MODEL!r}.",
            file=sys.stderr,
        )
        selected_model = DEFAULT_GEMINI_MODEL
        resp = _generate_content(api_base, selected_model, api_key, prompt)

    if resp.status_code >= 300:
        raise RuntimeError(f"Gemini API error for model {selected_model}: {resp.status_code} {resp.text}")

    data = resp.json()
    candidates = data.get("candidates") or []
    if not candidates:
        return {}
    text = candidates[0].get("content", {}).get("parts", [{}])[0].get("text", "")
    if not text:
        return {}
    return extract_json(text)
