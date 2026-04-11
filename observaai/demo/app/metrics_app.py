#!/usr/bin/env python3
from http.server import BaseHTTPRequestHandler, HTTPServer
import math
import time


START_TIME = time.time()


def build_metrics() -> str:
    elapsed = max(time.time() - START_TIME, 1.0)
    phase = int(elapsed // 30)
    success_total = int(480 + elapsed * 9.5 + phase * 18)
    error_total = int(8 + elapsed * 0.18 + (phase % 4) * 2)
    total = success_total + error_total

    checkout_share = int(total * 0.72)
    health_share = total - checkout_share
    inflight = 2 + int(2 * (1 + math.sin(elapsed / 12)))
    business_orders = int(40 + elapsed * 0.11)

    bucket_counts = {
        "0.1": int(total * 0.18),
        "0.3": int(total * 0.52),
        "0.5": int(total * 0.76),
        "1.0": int(total * 0.93),
        "+Inf": total,
    }
    duration_sum = round(total * (0.19 + 0.02 * math.sin(elapsed / 20)), 3)

    lines = [
        "# HELP service_requests_total Dummy HTTP request counter for ObservaAI demo mode.",
        "# TYPE service_requests_total counter",
        f'service_requests_total{{method="GET",route="/checkout",status="200"}} {checkout_share - error_total}',
        f'service_requests_total{{method="GET",route="/checkout",status="500"}} {error_total}',
        f'service_requests_total{{method="GET",route="/health",status="200"}} {health_share}',
        "# HELP service_request_duration_seconds Request latency histogram for ObservaAI demo mode.",
        "# TYPE service_request_duration_seconds histogram",
    ]

    for upper_bound, count in bucket_counts.items():
        lines.append(f'service_request_duration_seconds_bucket{{le="{upper_bound}"}} {count}')
    lines.extend(
        [
            f"service_request_duration_seconds_sum {duration_sum}",
            f"service_request_duration_seconds_count {total}",
            "# HELP service_http_inflight_requests Simulated in-flight requests.",
            "# TYPE service_http_inflight_requests gauge",
            f"service_http_inflight_requests {inflight}",
            "# HELP service_orders_completed_total Simulated business transaction counter.",
            "# TYPE service_orders_completed_total counter",
            f"service_orders_completed_total {business_orders}",
            "# HELP service_requests_errors_total Simulated request error counter.",
            "# TYPE service_requests_errors_total counter",
            f"service_requests_errors_total {error_total}",
            "# HELP observaai_demo_uptime_seconds Demo app uptime.",
            "# TYPE observaai_demo_uptime_seconds gauge",
            f"observaai_demo_uptime_seconds {int(elapsed)}",
        ]
    )
    return "\n".join(lines) + "\n"


class DemoHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/metrics":
            payload = build_metrics().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return

        body = (
            "<html><body><h1>ObservaAI Demo Metrics</h1>"
            "<p>Prometheus metrics are available at <a href=\"/metrics\">/metrics</a>.</p>"
            "</body></html>"
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


if __name__ == "__main__":
    HTTPServer(("0.0.0.0", 8000), DemoHandler).serve_forever()
