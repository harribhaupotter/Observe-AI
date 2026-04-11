#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

docker compose -f "$SCRIPT_DIR/docker-compose.yml" up -d --build

echo "Waiting for demo services..."
for _ in $(seq 1 60); do
  if curl -fsS http://localhost:18080/metrics >/dev/null 2>&1 \
    && curl -fsS http://localhost:9091/-/ready >/dev/null 2>&1 \
    && curl -fsS http://localhost:3001/api/health >/dev/null 2>&1; then
    echo
    echo "ObservaAI demo stack is ready."
    echo "Grafana:    http://localhost:3001  (admin/admin)"
    echo "Prometheus: http://localhost:9091"
    echo "Metrics:    http://localhost:18080/metrics"
    exit 0
  fi
  sleep 2
done

echo "Demo stack did not become ready in time." >&2
exit 1
