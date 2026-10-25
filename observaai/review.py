"""PR review body and inline comments."""

from __future__ import annotations


def build_review_summary(gaps: list[dict], dashboards: list[dict], alerts: list[dict]) -> str:
    lines = []
    lines.append("ObservaAI PR Analysis")
    lines.append("")
    lines.append(f"Gaps detected: {len(gaps)}")
    if gaps:
        for g in gaps[:10]:
            lines.append(
                f"- {g.get('type', 'gap')} gap: {g.get('message', '').strip()} ({g.get('file')}:{g.get('line')})"
            )
    lines.append("")
    if dashboards:
        lines.append("Suggested Grafana panels (examples):")
        for d in dashboards[:5]:
            title = d.get("title", "panel")
            promql = d.get("promql", "")
            lines.append(f"- {title}: `{promql}`")
        lines.append("")
    if alerts:
        lines.append("Suggested Prometheus alert rules (examples):")
        for a in alerts[:5]:
            name = a.get("name", "alert")
            expr = a.get("expr", "")
            lines.append(f"- {name}: `{expr}`")
        lines.append("")
    lines.append(
        "Use `/observaai plan`, `/observaai dashboard create`, `/observaai alert create`, or `/observaai bundle create` in a PR comment to provision Grafana resources or generate artifact bundles."
    )
    return "\n".join(lines)


def build_inline_comments(gaps: list[dict], files: dict[str, dict], max_comments: int) -> list[dict]:
    comments = []
    for g in gaps:
        path = g.get("file")
        line = g.get("line")
        if not path or not line:
            continue
        file_info = files.get(path)
        if not file_info:
            continue
        if line not in file_info["added_line_numbers"]:
            continue
        body = f"ObservaAI: {g.get('message', '').strip()}\nSuggestion: {g.get('suggestion', '').strip()}"
        comments.append({"path": path, "line": int(line), "side": "RIGHT", "body": body})
        if len(comments) >= max_comments:
            break
    return comments
