"""End-to-end PR analysis: diff -> heuristics -> Gemini -> merged suggestions."""

from __future__ import annotations

import os
import sys

from .diff import parse_diff
from .github import fetch_pr_diff
from .heuristics import fallback_suggestions, heuristic_gaps, merge_results
from .llm import build_prompt, call_gemini


def analyze_pr_observability(repo: str, pr_number: int) -> tuple[dict[str, dict], list[dict], list[dict], list[dict]]:
    token = os.environ.get("GITHUB_TOKEN", "")

    diff_text = fetch_pr_diff(repo, pr_number, token)
    files = parse_diff(diff_text)
    heuristics = heuristic_gaps(files)

    service_name = os.environ.get("OBSERVA_SERVICE_NAME", "")
    metric_prefix = os.environ.get("OBSERVA_DEFAULT_METRIC_PREFIX", "")
    team_tags = os.environ.get("OBSERVA_TEAM_TAGS", "")

    diff_snippet = "\n".join(diff_text.splitlines()[:800])
    prompt = build_prompt(diff_snippet, service_name, metric_prefix, team_tags)

    ai_result = {}
    api_key = os.environ.get("GEMINI_API_KEY", "")
    if api_key:
        try:
            ai_result = call_gemini(
                prompt,
                api_key=api_key,
                api_base=os.environ.get("GEMINI_API_BASE", ""),
                model=os.environ.get("GEMINI_MODEL", ""),
            )
        except Exception as e:
            print(f"Gemini call failed, continuing with heuristics: {e}", file=sys.stderr)

    gaps, dashboards, alerts = merge_results(heuristics, ai_result)
    if not dashboards or not alerts:
        fallback_dashboards, fallback_alerts = fallback_suggestions(gaps, metric_prefix)
        if not dashboards:
            dashboards = fallback_dashboards
        if not alerts:
            alerts = fallback_alerts

    return files, gaps, dashboards, alerts
