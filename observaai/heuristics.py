"""Keyword heuristics for observability gaps, and fallback dashboards/alerts when the LLM is unavailable."""

from __future__ import annotations

from .config import DEFAULT_METRIC_PREFIX, DEFAULT_REFRESH

LOG_KEYWORDS = ["log.", "logger", "slog", "zap", "console.", "print(", "logging."]


METRIC_KEYWORDS = ["metric", "prometheus", "statsd", "datadog", "otel", "histogram", "counter", "gauge"]


TRACE_KEYWORDS = ["trace", "span", "opentelemetry", "otel"]


RISK_KEYWORDS = [
    "http",
    "route",
    "handler",
    "endpoint",
    "grpc",
    "kafka",
    "queue",
    "job",
    "cron",
    "requests",
    "axios",
    "fetch",
    "db.",
    "sql",
    "redis",
    "s3",
    "gcs",
    "pubsub",
]


ERROR_KEYWORDS = ["error", "err", "exception", "throw", "raise", "panic", "catch", "except"]


def contains_any(text: str, keywords: list[str]) -> bool:
    t = text.lower()
    return any(k in t for k in keywords)


def heuristic_gaps(files: dict[str, dict]) -> list[dict]:
    gaps = []

    for path, info in files.items():
        added = info["added_lines"]
        if not added:
            continue

        added_text = "\n".join([t for _, t in added]).lower()
        has_metrics = contains_any(added_text, METRIC_KEYWORDS)
        has_traces = contains_any(added_text, TRACE_KEYWORDS)
        has_risky = contains_any(added_text, RISK_KEYWORDS)

        # Metric gap for risky code paths
        if has_risky and not has_metrics:
            line_num = added[0][0]
            gaps.append(
                {
                    "file": path,
                    "line": line_num,
                    "type": "metric",
                    "message": "Potential missing metrics for new operational behavior.",
                    "suggestion": "Add counters and latency histograms for this code path.",
                }
            )

        # Trace gap for external calls
        if has_risky and not has_traces:
            line_num = added[0][0]
            gaps.append(
                {
                    "file": path,
                    "line": line_num,
                    "type": "trace",
                    "message": "Potential missing trace spans for new external interaction.",
                    "suggestion": "Wrap external calls with tracing spans (OpenTelemetry).",
                }
            )

        # Log gap around error handling
        for i, (line_num, text) in enumerate(added):
            if contains_any(text, ERROR_KEYWORDS):
                window = "\n".join([t for _, t in added[max(i - 3, 0) : i + 4]]).lower()
                if not contains_any(window, LOG_KEYWORDS):
                    gaps.append(
                        {
                            "file": path,
                            "line": line_num,
                            "type": "log",
                            "message": "Error handling added without nearby structured logging.",
                            "suggestion": "Log the error with context before returning/raising.",
                        }
                    )
                    break

    return gaps


def merge_results(heuristic: list[dict], ai: dict) -> tuple[list[dict], list[dict], list[dict]]:
    gaps = list(heuristic)
    if ai and isinstance(ai, dict):
        gaps.extend(ai.get("gaps", []) or [])
    dashboards = (ai or {}).get("dashboard_panels", []) or []
    alerts = (ai or {}).get("alert_rules", []) or []
    return gaps, dashboards, alerts


def fallback_suggestions(gaps: list[dict], metric_prefix: str) -> tuple[list[dict], list[dict]]:
    if not gaps:
        return [], []
    prefix = metric_prefix or DEFAULT_METRIC_PREFIX
    dashboards = [
        {
            "title": "Request Rate",
            "panel_type": "timeseries",
            "promql": f"rate({prefix}_requests_total[5m])",
            "legend": "{{method}} {{route}}",
            "unit": "reqps",
            "description": "Requests per second across the changed service.",
            "width": 12,
            "height": 8,
            "refresh": DEFAULT_REFRESH,
        },
        {
            "title": "P95 Latency",
            "panel_type": "timeseries",
            "promql": f"histogram_quantile(0.95, sum(rate({prefix}_request_duration_seconds_bucket[5m])) by (le))",
            "legend": "p95",
            "unit": "s",
            "description": "P95 request latency based on Prometheus histogram buckets.",
            "width": 12,
            "height": 8,
            "thresholds": [
                {"color": "orange", "value": 0.5},
                {"color": "red", "value": 1.0},
            ],
            "refresh": DEFAULT_REFRESH,
        },
        {
            "title": "Error Rate",
            "panel_type": "timeseries",
            "promql": (
                f'sum(rate({prefix}_requests_total{{status=~"5.."}}[5m])) '
                f"/ clamp_min(sum(rate({prefix}_requests_total[5m])), 0.0001)"
            ),
            "legend": "5xx ratio",
            "unit": "percentunit",
            "description": "Ratio of 5xx responses to total requests.",
            "width": 12,
            "height": 8,
            "thresholds": [
                {"color": "orange", "value": 0.02},
                {"color": "red", "value": 0.05},
            ],
            "refresh": DEFAULT_REFRESH,
        },
    ]
    alerts = [
        {
            "name": "HighErrorRate",
            "expr": f'rate({prefix}_requests_total{{status=~"5.."}}[5m]) / rate({prefix}_requests_total[5m]) > 0.05',
            "for": "5m",
            "severity": "warning",
            "summary": "High 5xx error rate",
        },
        {
            "name": "HighLatencyP95",
            "expr": f"histogram_quantile(0.95, sum(rate({prefix}_request_duration_seconds_bucket[5m])) by (le)) > 1.0",
            "for": "5m",
            "severity": "warning",
            "summary": "P95 latency above 1s",
        },
    ]
    return dashboards, alerts
