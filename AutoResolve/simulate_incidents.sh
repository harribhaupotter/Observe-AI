#!/bin/bash
# =============================================================================
# simulate_incidents.sh — AutoResolve Real-World Incident Simulator
# =============================================================================
# Injects deterministic Kubernetes failures into a running kind cluster,
# posts them directly to the AutoResolve API (no PagerDuty required),
# watches the AI agent analyse and auto-fix each one.
#
# Scenarios match test_5_scenarios.py exactly — same titles, descriptions,
# service names, severity, alert_source, and metadata fields.
# The difference: real K8s workloads are created first so the backend gets
# real pod names and real K8s API / Prometheus data instead of simulation.
#
# Usage:
#   ./simulate_incidents.sh [1-5|all|random|clean|status]
#
# Scenarios:
#   1  High CPU        — CPU pegged at 95%; agent checks HPA + scales
#   2  Disk Full       — Disk at 97%; agent checks node pressure + cleans logs
#   3  API Failure     — HTTP 500 / 25% error rate; agent switches to fallback
#   4  Service Down    — CrashLoopBackOff; agent restarts pod
#   5  Repeated Failure — 3 prior auto-fixes already tried; agent escalates
# =============================================================================

set -euo pipefail

# ── Config ────────────────────────────────────────────────────────────────────
NAMESPACE="${NAMESPACE:-oncall-demo}"
API_BASE="${AUTOSOLVE_API:-http://localhost:8000}"
API_URL="${API_BASE}/api/v1/incidents"
KUBECONTEXT="${KUBECONTEXT:-kind-oncall-test}"
POLL_INTERVAL=5
MAX_WAIT=90    # seconds to wait for AI analysis

# Images known to be pre-pulled in the kind cluster (avoids pull timeouts)
IMG_CRASH="busybox:latest"
IMG_STRESS="polinux/stress"
IMG_NGINX="nginx:1.21"

# ── Colours ───────────────────────────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'
BLUE='\033[0;34m'; CYAN='\033[0;36m'; BOLD='\033[1m'; NC='\033[0m'

# All display helpers write to stderr so command substitution $() captures only real return values
log()    { echo -e "${BOLD}${BLUE}▶${NC} $*" >&2; }
ok()     { echo -e "${GREEN}✅ $*${NC}" >&2; }
warn()   { echo -e "${YELLOW}⚠️  $*${NC}" >&2; }
fail()   { echo -e "${RED}❌ $*${NC}" >&2; }
header() {
    echo "" >&2
    echo -e "${BOLD}${CYAN}══════════════════════════════════════════════════${NC}" >&2
    echo -e "${BOLD}${CYAN}  $*${NC}" >&2
    echo -e "${BOLD}${CYAN}══════════════════════════════════════════════════${NC}" >&2
}
divider() { echo -e "${CYAN}──────────────────────────────────────────────────${NC}" >&2; }

kube() { kubectl --context "$KUBECONTEXT" "$@"; }

# ── Prerequisite check ────────────────────────────────────────────────────────
check_deps() {
    for cmd in kubectl curl python3; do
        if ! command -v "$cmd" &>/dev/null; then
            fail "Required: $cmd not found"; exit 1
        fi
    done

    if ! kubectl config get-contexts "$KUBECONTEXT" &>/dev/null; then
        fail "kubectl context '$KUBECONTEXT' not found"
        echo "  Available contexts:"; kubectl config get-contexts --no-headers | awk '{print "  "$2}'
        exit 1
    fi

    if ! kube get ns "$NAMESPACE" &>/dev/null; then
        warn "Namespace $NAMESPACE not found — creating..."
        kube create namespace "$NAMESPACE"
    fi

    if ! curl -sf "${API_BASE}/health" -o /dev/null; then
        fail "AutoResolve API not reachable at ${API_BASE}/health"
        fail "Make sure the stack is running: docker compose up -d"
        exit 1
    fi
    ok "Prerequisites OK (cluster: $KUBECONTEXT, namespace: $NAMESPACE, api: $API_BASE)"
}

# ── K8s helpers ───────────────────────────────────────────────────────────────

# Wait until at least one pod for a deployment label appears
wait_for_pod() {
    local deploy=$1 max=${2:-40}
    log "Waiting for pod (app=$deploy) to appear..."
    for _ in $(seq 1 $max); do
        local pod
        pod=$(kube get pods -n "$NAMESPACE" -l "app=$deploy" \
              --no-headers -o custom-columns=":metadata.name" 2>/dev/null | grep -v "^$" | head -1 || true)
        if [ -n "$pod" ]; then
            echo "$pod"
            return 0
        fi
        sleep 1
    done
    echo ""
}

# Wait until pod reaches Running phase (for scenarios that don't crash)
wait_for_running() {
    local deploy=$1 max=${2:-60}
    log "Waiting for pod (app=$deploy) to be Running..."
    local pod="" phase=""
    for i in $(seq 1 $max); do
        pod=$(kube get pods -n "$NAMESPACE" -l "app=$deploy" \
              --no-headers -o custom-columns=":metadata.name" 2>/dev/null | grep -v "^$" | head -1 || true)
        if [ -n "$pod" ]; then
            phase=$(kube get pod "$pod" -n "$NAMESPACE" -o jsonpath='{.status.phase}' 2>/dev/null || true)
            if [ "$phase" = "Running" ]; then
                ok "Pod Running: $pod"
                echo "$pod"
                return 0
            fi
        fi
        printf "  [%2d/%d] pod=%-40s phase=%s\r" "$i" "$max" "${pod:-(none)}" "${phase:-(unknown)}" >&2
        sleep 1
    done
    echo ""
    warn "Pod not Running after ${max}s — posting incident anyway"
    echo "$pod"
}

# Wait until pod reaches a target state.
# target can be: "CrashLoopBackOff" | "OOMKilled" | "ImagePullBackOff" | "crashed" (any exit)
wait_for_reason() {
    local pod=$1 target=$2 max=${3:-90}
    log "Waiting for '$pod' → $target (up to ${max}s)..."
    local reason="" restarts=0
    for i in $(seq 1 $max); do
        # Collect all reason fields: waiting, terminated, lastTerminated
        reason=$(kube get pod "$pod" -n "$NAMESPACE" -o json 2>/dev/null | python3 -c "
import sys,json,re
try:
    d=json.load(sys.stdin)
    reasons=[]
    for cs in d.get('status',{}).get('containerStatuses',[]):
        for path in [['state','waiting','reason'],['state','terminated','reason'],['lastState','terminated','reason']]:
            v=cs
            for k in path:
                v=(v or {}).get(k)
            if v: reasons.append(v)
    print(','.join(reasons) if reasons else '')
except: print('')
" 2>/dev/null || true)
        restarts=$(kube get pod "$pod" -n "$NAMESPACE" \
            -o jsonpath='{.status.containerStatuses[0].restartCount}' 2>/dev/null || echo 0)

        # Match: exact target string, OR "crashed" shorthand (any exit / error)
        if [[ "$reason" == *"$target"* ]]; then
            ok "Reached: $reason  (restarts: $restarts)"
            return 0
        fi
        if [[ "$target" == "crashed" && ( "$reason" == *"Error"* || "$reason" == *"CrashLoop"* || "$reason" == *"OOMKill"* ) ]]; then
            ok "Crashed: $reason  (restarts: $restarts)"
            return 0
        fi
        # For CrashLoopBackOff: restartCount ≥ 2 is enough evidence even if waiting state not set yet
        if [[ "$target" == "CrashLoopBackOff" && "$restarts" -ge 2 ]]; then
            ok "Crash confirmed: $restarts restarts (state: ${reason:-(between restarts)})"
            return 0
        fi
        printf "  [%2d/%d] state=%-35s restarts=%s\r" "$i" "$max" "${reason:-(pending)}" "$restarts" >&2
        sleep 1
    done
    echo ""
    warn "Timed out after ${max}s. Last: reason='${reason}' restarts=$restarts"
    # Don't fail — post the incident anyway if we have a pod name
}

# Restart count from pod status
restart_count() {
    kube get pod "$1" -n "$NAMESPACE" \
        -o jsonpath='{.status.containerStatuses[0].restartCount}' 2>/dev/null || echo "0"
}

# ── API helpers ───────────────────────────────────────────────────────────────

post_incident() {
    local json=$1
    local resp
    resp=$(curl -s -X POST "$API_URL/" \
        -H "Content-Type: application/json" \
        -d "$json") || { fail "curl POST failed"; return 1; }

    # Show error if API returned one
    local err
    err=$(echo "$resp" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('detail',''))" 2>/dev/null || true)
    if [ -n "$err" ]; then
        fail "API error: $err"
        echo "$resp"
        return 1
    fi

    echo "$resp" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])"
}

poll_analysis() {
    local id=$1
    log "Polling analysis for incident $id..."
    local elapsed=0
    while [ $elapsed -lt $MAX_WAIT ]; do
        local resp
        resp=$(curl -s "$API_URL/$id/analysis" 2>/dev/null || true)
        if [ -n "$resp" ]; then
            local status
            status=$(echo "$resp" | python3 -c \
                "import sys,json; d=json.load(sys.stdin); print(d.get('status',''))" 2>/dev/null || true)

            if [ "$status" = "analyzed" ]; then
                python3 - "$resp" >&2 <<'PY'
import sys, json
resp = json.loads(sys.argv[1])
strategy   = resp.get('strategy', '?')
pod_reason = resp.get('pod_reason') or 'healthy'
conf       = int(resp.get('confidence_score', 0) * 100)
tools      = [c['tool'] for c in resp.get('mcp_calls', [])]
acts       = resp.get('actions_taken', [])
action     = acts[0]['action'] if acts else '(none)'
msg        = acts[0].get('message', '') if acts else ''
summary    = (resp.get('summary') or '')[:120]

CYAN  = '\033[0;36m'
GREEN = '\033[0;32m'
YELLOW= '\033[1;33m'
BOLD  = '\033[1m'
NC    = '\033[0m'

print(f"\n{CYAN}──────────────────────────────────────────────────{NC}")
print(f"  {BOLD}Strategy:  {NC}{CYAN}{strategy}{NC}")
print(f"  {BOLD}Pod state: {NC}{pod_reason}")
print(f"  {BOLD}Confidence:{NC} {GREEN}{conf}%{NC}")
print(f"  {BOLD}Tools ({len(tools)}): {NC}{', '.join(tools)}")
print(f"  {BOLD}Action:    {NC}{YELLOW}{action}{NC}")
if msg: print(f"  {BOLD}Result:    {NC}{msg}")
if summary: print(f"  {BOLD}Summary:   {NC}{summary}...")
print(f"{CYAN}──────────────────────────────────────────────────{NC}")
PY
                return 0
            fi
        fi
        printf "  AI agent working... [%ds/%ds]\r" "$elapsed" "$MAX_WAIT" >&2
        sleep $POLL_INTERVAL
        elapsed=$((elapsed + POLL_INTERVAL))
    done
    echo ""
    warn "Analysis did not complete in ${MAX_WAIT}s"
}

# ── Scenario 1: High CPU ──────────────────────────────────────────────────────
scenario_cpu() {
    header "Scenario 1 — High CPU  (cpu-demo)"

    kube apply -n "$NAMESPACE" --validate=false -f - <<YAML
apiVersion: apps/v1
kind: Deployment
metadata:
  name: cpu-demo
  labels: {app: cpu-demo, scenario: "high-cpu"}
spec:
  replicas: 1
  selector:
    matchLabels: {app: cpu-demo}
  template:
    metadata:
      labels: {app: cpu-demo}
    spec:
      containers:
      - name: app
        image: $IMG_STRESS
        command: ["stress"]
        args: ["--cpu", "4", "--timeout", "3600s"]
        resources:
          limits:   {cpu: "100m", memory: 64Mi}
          requests: {cpu: "50m",  memory: 32Mi}
YAML

    local pod
    pod=$(wait_for_running "cpu-demo" 60)
    if [ -z "$pod" ]; then fail "Pod did not appear — check cluster"; return 1; fi
    ok "Pod: $pod"

    log "Posting to AutoResolve API..."
    local id
    id=$(post_incident "{
        \"title\": \"High CPU detected on cpu-demo\",
        \"description\": \"CPU utilization has exceeded 90% threshold\",
        \"severity\": \"high\",
        \"service_name\": \"cpu-demo\",
        \"alert_source\": \"grafana\",
        \"metadata\": {
            \"cpu_percent\": 95,
            \"pod_name\": \"$pod\",
            \"deployment_name\": \"cpu-demo\",
            \"namespace\": \"$NAMESPACE\"
        }
    }") || return 1
    ok "Incident: $id"
    echo -e "  ${BLUE}http://localhost:3000/incidents/$id${NC}" >&2
    poll_analysis "$id"
}

# ── Scenario 2: Disk Full ─────────────────────────────────────────────────────
scenario_disk() {
    header "Scenario 2 — Disk Full  (disk-demo)"

    kube apply -n "$NAMESPACE" --validate=false -f - <<YAML
apiVersion: apps/v1
kind: Deployment
metadata:
  name: disk-demo
  labels: {app: disk-demo, scenario: "disk-full"}
spec:
  replicas: 1
  selector:
    matchLabels: {app: disk-demo}
  template:
    metadata:
      labels: {app: disk-demo}
    spec:
      containers:
      - name: app
        image: $IMG_CRASH
        command: ["sh", "-c", "dd if=/dev/zero of=/tmp/bigfile bs=1M count=400 2>/dev/null; echo 'ERROR write /var/log/app.log: no space left on device'; echo 'FATAL application cannot write logs -- disk full'; sleep 3600"]
        resources:
          limits:   {cpu: "200m", memory: 128Mi}
          requests: {cpu: "100m", memory: 64Mi}
YAML

    local pod
    pod=$(wait_for_running "disk-demo" 60)
    if [ -z "$pod" ]; then fail "Pod did not appear — check cluster"; return 1; fi
    ok "Pod: $pod"

    log "Posting to AutoResolve API..."
    local id
    id=$(post_incident "{
        \"title\": \"Disk Space Critical on disk-demo\",
        \"description\": \"Free space is less than 5%\",
        \"severity\": \"critical\",
        \"service_name\": \"disk-demo\",
        \"alert_source\": \"prometheus\",
        \"metadata\": {
            \"disk_percent\": 97,
            \"pod_name\": \"$pod\",
            \"deployment_name\": \"disk-demo\",
            \"namespace\": \"$NAMESPACE\"
        }
    }") || return 1
    ok "Incident: $id"
    echo -e "  ${BLUE}http://localhost:3000/incidents/$id${NC}" >&2
    poll_analysis "$id"
}

# ── Scenario 3: API Failure ───────────────────────────────────────────────────
scenario_api() {
    header "Scenario 3 — API Failure  (api-demo)"

    # Deploy broken primary + healthy fallback side by side
    kube apply -n "$NAMESPACE" --validate=false -f - <<YAML
apiVersion: apps/v1
kind: Deployment
metadata:
  name: api-demo
  labels: {app: api-demo, scenario: "api-failure"}
spec:
  replicas: 2
  selector:
    matchLabels: {app: api-demo}
  template:
    metadata:
      labels: {app: api-demo}
    spec:
      containers:
      - name: app
        image: $IMG_NGINX
        ports:
        - containerPort: 80
        readinessProbe:
          httpGet: {path: /status-500, port: 80}
          initialDelaySeconds: 3
          periodSeconds: 5
          failureThreshold: 3
        resources:
          limits:   {cpu: "200m", memory: 64Mi}
          requests: {cpu: "100m", memory: 32Mi}
---
apiVersion: v1
kind: Service
metadata:
  name: api-demo
  namespace: $NAMESPACE
spec:
  selector: {app: api-demo}
  ports:
  - port: 80
    targetPort: 80
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: api-demo-fallback
  labels: {app: api-demo-fallback, scenario: "api-failure"}
spec:
  replicas: 2
  selector:
    matchLabels: {app: api-demo-fallback}
  template:
    metadata:
      labels: {app: api-demo-fallback}
    spec:
      containers:
      - name: app
        image: $IMG_NGINX
        ports:
        - containerPort: 80
        resources:
          limits:   {cpu: "200m", memory: 64Mi}
          requests: {cpu: "100m", memory: 32Mi}
YAML

    local pod
    pod=$(wait_for_pod "api-demo" 40)
    if [ -z "$pod" ]; then fail "Pod did not appear — check cluster"; return 1; fi
    ok "Pod: $pod"

    # Let readiness probe fail a few times so events accumulate
    log "Waiting 15s for readiness probe failures to accumulate..."
    sleep 15

    log "Posting to AutoResolve API..."
    local id
    id=$(post_incident "{
        \"title\": \"500 Internal Server Errors Spiking on api-demo\",
        \"description\": \"High API error rate observed\",
        \"severity\": \"high\",
        \"service_name\": \"api-demo\",
        \"alert_source\": \"datadog\",
        \"metadata\": {
            \"error_rate_percent\": 25,
            \"http_status\": 500,
            \"pod_name\": \"$pod\",
            \"deployment_name\": \"api-demo\",
            \"namespace\": \"$NAMESPACE\",
            \"fallback_service\": \"api-demo-fallback\"
        }
    }") || return 1
    ok "Incident: $id"
    echo -e "  ${BLUE}http://localhost:3000/incidents/$id${NC}" >&2
    poll_analysis "$id"
}

# ── Scenario 4: Service Down (CrashLoopBackOff) ───────────────────────────────
scenario_down() {
    header "Scenario 4 — Service Down / CrashLoopBackOff  (svc-demo)"

    kube apply -n "$NAMESPACE" --validate=false -f - <<YAML
apiVersion: apps/v1
kind: Deployment
metadata:
  name: svc-demo
  labels: {app: svc-demo, scenario: "crashloop"}
spec:
  replicas: 1
  selector:
    matchLabels: {app: svc-demo}
  template:
    metadata:
      labels: {app: svc-demo}
    spec:
      containers:
      - name: app
        image: $IMG_CRASH
        command: ["sh", "-c", "echo 'FATAL: postgres:5432 connection refused'; echo 'FATAL: DB_HOST env var missing'; sleep 2; exit 1"]
        resources:
          limits:   {memory: 64Mi, cpu: 100m}
          requests: {memory: 32Mi, cpu: 50m}
YAML

    local pod
    pod=$(wait_for_pod "svc-demo" 40)
    if [ -z "$pod" ]; then fail "Pod did not appear — check cluster"; return 1; fi
    ok "Pod: $pod"

    wait_for_reason "$pod" "CrashLoopBackOff" 90
    local rc; rc=$(restart_count "$pod")
    ok "Restarts so far: $rc"

    log "Posting to AutoResolve API..."
    local id
    id=$(post_incident "{
        \"title\": \"CrashLoopBackOff on svc-demo\",
        \"description\": \"The service is crashing continuously\",
        \"severity\": \"critical\",
        \"service_name\": \"svc-demo\",
        \"alert_source\": \"kubernetes\",
        \"metadata\": {
            \"restart_count\": $rc,
            \"pod_name\": \"$pod\",
            \"deployment_name\": \"svc-demo\",
            \"namespace\": \"$NAMESPACE\"
        }
    }") || return 1
    ok "Incident: $id"
    echo -e "  ${BLUE}http://localhost:3000/incidents/$id${NC}" >&2
    poll_analysis "$id"
}

# ── Scenario 5: Repeated Failure → Escalation ────────────────────────────────
scenario_escalate() {
    header "Scenario 5 — Repeated Failure / Escalation  (esc-demo)"

    kube apply -n "$NAMESPACE" --validate=false -f - <<YAML
apiVersion: apps/v1
kind: Deployment
metadata:
  name: esc-demo
  labels: {app: esc-demo, scenario: "escalation"}
spec:
  replicas: 1
  selector:
    matchLabels: {app: esc-demo}
  template:
    metadata:
      labels: {app: esc-demo}
    spec:
      containers:
      - name: app
        image: $IMG_CRASH
        command: ["sh", "-c", "echo 'FATAL: config validation failed — DB_HOST not set'; echo 'FATAL: cannot start without required environment variables'; sleep 1; exit 1"]
        resources:
          limits:   {memory: 64Mi, cpu: 100m}
          requests: {memory: 32Mi, cpu: 50m}
YAML

    local pod
    pod=$(wait_for_pod "esc-demo" 40)
    if [ -z "$pod" ]; then fail "Pod did not appear — check cluster"; return 1; fi
    ok "Pod: $pod"

    log "Letting crash loop accumulate restarts (35s)..."
    local i=0
    while [ $i -lt 35 ]; do
        local rc; rc=$(restart_count "$pod")
        printf "  Restarts so far: %-3s  [%ds/35s]\r" "$rc" "$i" >&2
        sleep 1
        i=$((i+1))
    done
    echo ""
    local rc; rc=$(restart_count "$pod")
    ok "Accumulated $rc restarts — simulating 3 prior auto-fix attempts"

    log "Posting escalation incident to AutoResolve API..."
    local id
    id=$(post_incident "{
        \"title\": \"Repeated Failure — esc-demo\",
        \"description\": \"Auto-fix threshold exceeded\",
        \"severity\": \"critical\",
        \"service_name\": \"esc-demo\",
        \"alert_source\": \"kubernetes\",
        \"metadata\": {
            \"restart_count\": $rc,
            \"auto_fix_attempts\": 3,
            \"pod_name\": \"$pod\",
            \"deployment_name\": \"esc-demo\",
            \"namespace\": \"$NAMESPACE\"
        }
    }") || return 1
    ok "Incident: $id"
    echo -e "  ${BLUE}http://localhost:3000/incidents/$id${NC}" >&2
    poll_analysis "$id"
}

# ── Cleanup ───────────────────────────────────────────────────────────────────
cleanup() {
    header "Cleanup — Removing Simulated Resources"
    for d in cpu-demo disk-demo api-demo api-demo-fallback svc-demo esc-demo; do
        if kube get deployment "$d" -n "$NAMESPACE" &>/dev/null 2>&1; then
            kube delete deployment "$d" -n "$NAMESPACE" --ignore-not-found=true
            ok "Deleted deployment: $d"
        fi
    done
    kube delete service api-demo -n "$NAMESPACE" --ignore-not-found=true 2>/dev/null || true
    ok "Cleanup complete"
}

# ── Status ────────────────────────────────────────────────────────────────────
show_status() {
    header "Cluster + Incident State"
    echo -e "${BOLD}Deployments in $NAMESPACE:${NC}"
    kube get deployments -n "$NAMESPACE" 2>/dev/null || echo "  (none)"
    echo ""
    echo -e "${BOLD}Pods in $NAMESPACE:${NC}"
    kube get pods -n "$NAMESPACE" -o wide 2>/dev/null || echo "  (none)"
    echo ""
    echo -e "${BOLD}Recent AutoResolve incidents:${NC}"
    curl -s "$API_URL/?limit=10&page=1" 2>/dev/null | python3 -c "
import sys, json
try:
    data = json.load(sys.stdin)
    incs = data.get('incidents', [])
    for i in incs[:10]:
        sev    = (i.get('severity') or '?')[:8]
        status = (i.get('status')   or '?')[:12]
        title  = (i.get('title')    or '?')[:60]
        print(f'  [{sev:<8}] [{status:<12}] {title}')
except Exception as e:
    print(f'  (parse error: {e})')
" 2>/dev/null || echo "  (could not reach API)"
}

# ── Usage ─────────────────────────────────────────────────────────────────────
usage() {
    cat <<EOF
${BOLD}AutoResolve Incident Simulator${NC}

Usage:  $0 [COMMAND]

  1        High CPU        → agent checks HPA + resource limits, scales deployment
  2        Disk Full       → agent checks node disk pressure, cleans logs
  3        API Failure     → agent checks service endpoints, switches to fallback
  4        Service Down    → CrashLoopBackOff; agent restarts pod
  5        Repeated Failure → 3 prior auto-fixes; agent escalates to Slack
  all      Run all 5 scenarios sequentially
  random   Run a random scenario
  clean    Delete all simulated deployments from the cluster
  status   Show current cluster + incident state

Environment:
  NAMESPACE      K8s namespace   (default: oncall-demo)
  KUBECONTEXT    kubectl context (default: kind-oncall-test)
  AUTOSOLVE_API  API base URL    (default: http://localhost:8000)
EOF
}

# ── Entry point ───────────────────────────────────────────────────────────────
echo -e "${BOLD}${CYAN}"
cat <<'BANNER'
   _         _        ____                 _
  /_\ _  _ _| |_ ___ |  _ \ ___  ___ ___ | |_   _____
 / _ \ || / _|  _/ _ \| |_) / -_)(_-</ _ \ \ \ / / -_)
/_/ \_\_,_\__|\__\___/|____/\___/___/\___/_|\_V_/\__|

  Incident Simulator  ·  no PagerDuty required
BANNER
echo -e "${NC}"

check_deps

case "${1:-}" in
    1)      scenario_cpu      ;;
    2)      scenario_disk     ;;
    3)      scenario_api      ;;
    4)      scenario_down     ;;
    5)      scenario_escalate ;;
    all)
        scenario_cpu;      sleep 2
        scenario_disk;     sleep 2
        scenario_api;      sleep 2
        scenario_down;     sleep 2
        scenario_escalate
        ;;
    random)
        n=$((1 + RANDOM % 5))
        warn "Random pick: Scenario $n"
        exec "$0" "$n"
        ;;
    clean)  cleanup     ;;
    status) show_status ;;
    -h|--help|help) usage ;;
    *)      usage ;;
esac

echo ""
echo -e "${GREEN}✅ Done. Dashboard → http://localhost:3000/incidents${NC}" >&2
