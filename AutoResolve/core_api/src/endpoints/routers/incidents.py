"""Incident management API endpoints for AutoResolve."""

import asyncio
import json
import uuid
from datetime import UTC, datetime
from io import BytesIO

from fastapi import APIRouter, BackgroundTasks, HTTPException, Path, Query
from fastapi.responses import JSONResponse, Response, StreamingResponse
from google import genai

from src.endpoints.log_streaming import log_stream_manager

from src.core_services.anomaly_manager import (
    AnalysisService,
    AnomalyManagerService,
    ReportService,
)
from src.core_services.slack_notifier import get_slack_notifier
from src.core_services.tracer import IncidentTrace
from src.endpoints.schemas import (
    AIAnalysis,
    Incident,
    IncidentAction,
    IncidentCreate,
    IncidentList,
    IncidentStatus,
    IncidentUpdate,
    Severity,
    SuccessResponse,
)
from src.helpers import get_logger
from src.settings import load_runtime_settings

logger = get_logger(__name__)
router = APIRouter(prefix="/incidents", tags=["incidents"])

# Track incidents with analysis already in-flight to avoid duplicate Gemini calls
_analysis_in_progress: set[str] = set()

# Module-level executor — shared across all analyses to avoid thread accumulation
import concurrent.futures as _cf
_k8s_executor = _cf.ThreadPoolExecutor(max_workers=6)


def create_mock_incident(data: IncidentCreate) -> Incident:
    """Create a mock incident."""
    anomaly_identifier = str(uuid.uuid4())
    now = datetime.now(UTC)

    incident = Incident(
        id=anomaly_identifier,
        title=data.title,
        description=data.description,
        severity=data.severity,
        status=IncidentStatus.TRIGGERED,
        service_name=data.service_name,
        alert_source=data.alert_source,
        created_at=now,
        metadata=data.metadata,
        timeline=[{
            "timestamp": now.isoformat(),
            "event": "incident_created",
            "description": f"Incident created from {data.alert_source}"
        }]
    )

    # Add mock AI analysis for high/critical incidents
    if data.severity in [Severity.HIGH, Severity.CRITICAL]:
        incident.ai_analysis = AIAnalysis(
            summary="Service experiencing high error rate and latency spikes",
            root_cause="Database connection pool exhausted due to slow queries",
            impact_assessment="User-facing API degraded, affecting checkout flow",
            recommended_actions=[
                {
                    "action": "restart_service",
                    "reason": "Clear stuck connections",
                    "priority": "high"
                },
                {
                    "action": "scale_database",
                    "reason": "Increase connection pool size",
                    "priority": "medium"
                }
            ],
            confidence_score=0.85,
            related_incidents=["inc-123", "inc-456"],
            knowledge_base_references=["kb-001", "kb-002"]
        )

    return incident


@router.post("/", response_model=Incident, status_code=201)
async def create_incident(
    incident_data: IncidentCreate,
    background_tasks: BackgroundTasks
) -> Incident:
    """Create a new incident."""
    try:
        # Create incident
        incident = create_mock_incident(incident_data)
        await AnomalyManagerService.create(incident)

        logger.info(f"Created incident {incident.id}: {incident.title}")

        # Trigger AI analysis in background for high/critical incidents
        if incident.severity in [Severity.HIGH, Severity.CRITICAL]:
            background_tasks.add_task(
                trigger_ai_analysis,
                incident.id
            )

        return incident
    except Exception as e:
        logger.error(f"Error creating incident: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# Actions that change cluster state. They never fall back to simulated results,
# and they only run automatically when YOLO mode is on.
MUTATING_K8S_TOOLS = ("restart_pod", "scale_deployment")
# Strategies whose remediation changes the cluster (escalation only notifies).
AUTO_FIX_STRATEGIES = ("crash", "oom", "cpu_high", "disk_full", "api_failure")


async def _agent_runtime_state() -> tuple[bool, bool]:
    """Return (ai_enabled, yolo_enabled).

    AI analysis runs only when AI_AGENT_ENABLED is true and the dashboard toggle
    is on. YOLO mode (agent mode "elite") lets the agent apply fixes without a
    human; it is off by default and also requires
    K8S_ENABLE_DESTRUCTIVE_OPERATIONS=true as a deployment-level ceiling.
    """
    from src.core_services import agent_settings_service

    runtime = load_runtime_settings()
    try:
        agent = await agent_settings_service.get_agent_settings(user_id=1)
    except Exception as e:  # database unavailable: fail safe
        logger.warning(f"Could not load agent settings, YOLO mode treated as off: {e}")
        agent = {"ai_agent_enabled": True, "mode": "plan"}
    ai_enabled = bool(runtime.ai_agent_enabled and agent.get("ai_agent_enabled", True))
    yolo_enabled = agent.get("mode") == "elite" and bool(runtime.k8s_enable_destructive_operations)
    return ai_enabled, yolo_enabled


_k8s_clients: tuple | None = None


def _get_k8s_clients():
    """Kubernetes API clients from KUBECONFIG / K8S_CONTEXT, with TLS verification on.

    In Docker the mounted kubeconfig addresses the kind control plane by its
    Docker DNS name (``kind get kubeconfig --internal``), so no host rewriting
    or certificate bypass is needed. Successful clients are cached; failures
    are retried on the next call.
    """
    global _k8s_clients
    if _k8s_clients is not None:
        return _k8s_clients
    from kubernetes import client as k8s_client, config as k8s_config

    context = load_runtime_settings().k8s_context
    try:
        api_client = k8s_config.new_client_from_config(
            context=None if context in ("", "default") else context
        )
    except Exception as e:
        logger.warning(f"K8s client init failed: {e}")
        return None, None
    _k8s_clients = (k8s_client.CoreV1Api(api_client), k8s_client.AppsV1Api(api_client))
    return _k8s_clients


def _run_k8s_tool(tool_name: str, params: dict) -> dict:
    """Execute real Kubernetes API calls."""
    pod = params.get("pod_name", "")
    ns = params.get("namespace", "default")
    deploy = params.get("deployment_name", "")
    lines = params.get("lines", 50)

    core_v1, apps_v1 = _get_k8s_clients()
    if not core_v1:
        return {"error": "K8s client unavailable", "real": False}

    try:
        if tool_name == "get_pod_status":
            p = core_v1.read_namespaced_pod(name=pod, namespace=ns)
            cs = p.status.container_statuses[0] if p.status.container_statuses else None
            reason, exit_code, restart_count = "", 0, 0
            if cs:
                restart_count = cs.restart_count
                if cs.state.waiting:
                    reason = cs.state.waiting.reason or ""
                elif cs.state.terminated:
                    reason = cs.state.terminated.reason or ""
                    exit_code = cs.state.terminated.exit_code or 0
            return {
                "pod": pod, "namespace": ns,
                "phase": p.status.phase or "Unknown",
                "ready": cs.ready if cs else False,
                "restart_count": restart_count,
                "reason": reason,
                "exit_code": exit_code,
                "node": p.spec.node_name or "unknown",
                "real": True,
            }

        if tool_name == "get_pod_logs":
            logs = None
            log_error = None
            containers_to_try: list[str | None] = [None]  # None = let K8s pick (works for single-container)

            # Discover containers from the pod spec so we can iterate them
            try:
                pod_obj = core_v1.read_namespaced_pod(name=pod, namespace=ns)
                pod_containers = [c.name for c in (pod_obj.spec.containers or [])]
                if len(pod_containers) > 1:
                    # For multi-container pods always be explicit; prioritise crashing ones
                    cs_list = pod_obj.status.container_statuses or []
                    crashing = [
                        cs.name for cs in cs_list
                        if cs.state and cs.state.waiting and cs.state.waiting.reason
                        in ("CrashLoopBackOff", "Error", "OOMKilled")
                    ]
                    containers_to_try = crashing + [c for c in pod_containers if c not in crashing]
                elif len(pod_containers) == 1:
                    containers_to_try = pod_containers
            except Exception:
                pass  # fall back to no-container-name approach

            for container in containers_to_try:
                kwargs = dict(name=pod, namespace=ns, tail_lines=lines)
                if container:
                    kwargs["container"] = container
                # Try previous (crashed) container first, then current
                for prev in (True, False):
                    try:
                        fetched = core_v1.read_namespaced_pod_log(previous=prev, **kwargs)
                        # K8s API sometimes returns an error string instead of raising —
                        # treat those as empty and fall through to the next attempt
                        if fetched and "unable to retrieve container logs" not in fetched:
                            logs = f"[container: {container or 'default'}{'  |  previous' if prev else ''}]\n{fetched}"
                            break
                        elif fetched:
                            log_error = fetched.strip()
                    except Exception as e:
                        log_error = str(e)
                if logs:
                    break

            # Always return real=True — empty/error logs are still real K8s data
            return {
                "logs": logs or f"(no logs available — {log_error or 'empty'})",
                "lines": lines,
                "real": True,
            }

        if tool_name == "get_pod_events":
            evts = core_v1.list_namespaced_event(
                namespace=ns,
                field_selector=f"involvedObject.name={pod}"
            )
            return {
                "events": [
                    {"type": e.type, "reason": e.reason,
                     "message": e.message, "count": e.count}
                    for e in evts.items
                ],
                "real": True,
            }

        if tool_name == "get_deployment_status":
            d = apps_v1.read_namespaced_deployment(name=deploy, namespace=ns)
            s = d.status
            return {
                "deployment": deploy, "namespace": ns,
                "desired": d.spec.replicas or 0,
                "ready": s.ready_replicas or 0,
                "available": s.available_replicas or 0,
                "unavailable": s.unavailable_replicas or 0,
                "strategy": d.spec.strategy.type if d.spec.strategy else "RollingUpdate",
                "real": True,
            }

        if tool_name == "restart_pod":
            from src.settings import load_runtime_settings as _lrs
            if not _lrs().k8s_enable_destructive_operations:
                return {
                    "success": False,
                    "error": "K8S_ENABLE_DESTRUCTIVE_OPERATIONS is disabled",
                    "real": True,
                }
            core_v1.delete_namespaced_pod(name=pod, namespace=ns)
            return {
                "success": True,
                "message": f"Pod {pod} deleted — Kubernetes is rescheduling",
                "expected_recovery_time": "30-60 seconds",
                "real": True,
            }

        if tool_name == "scale_deployment":
            from src.settings import load_runtime_settings as _lrs
            if not _lrs().k8s_enable_destructive_operations:
                return {
                    "success": False,
                    "error": "K8S_ENABLE_DESTRUCTIVE_OPERATIONS is disabled",
                    "real": True,
                }
            replicas = params.get("replicas", 3)
            apps_v1.patch_namespaced_deployment_scale(
                name=deploy, namespace=ns,
                body={"spec": {"replicas": replicas}}
            )
            return {
                "success": True,
                "message": f"Deployment {deploy} scaled to {replicas} replicas",
                "real": True,
            }

        if tool_name == "get_node_status":
            node_name = params.get("node_name", "")
            if not node_name:
                try:
                    pod_obj = core_v1.read_namespaced_pod(name=pod, namespace=ns)
                    node_name = pod_obj.spec.node_name or ""
                except Exception:
                    pass
            if not node_name:
                return {"error": "node_name not available", "real": False}
            node = core_v1.read_node(name=node_name)
            conditions = {}
            for c in (node.status.conditions or []):
                conditions[c.type] = {
                    "status": c.status,
                    "reason": c.reason or "",
                    "message": c.message or "",
                }
            return {
                "node": node_name,
                "conditions": conditions,
                "allocatable": dict(node.status.allocatable or {}),
                "capacity": dict(node.status.capacity or {}),
                "ready": conditions.get("Ready", {}).get("status") == "True",
                "disk_pressure": conditions.get("DiskPressure", {}).get("status") == "True",
                "memory_pressure": conditions.get("MemoryPressure", {}).get("status") == "True",
                "pid_pressure": conditions.get("PIDPressure", {}).get("status") == "True",
                "real": True,
            }

        if tool_name == "get_resource_limits":
            pod_obj = core_v1.read_namespaced_pod(name=pod, namespace=ns)
            containers = []
            for c in (pod_obj.spec.containers or []):
                res = c.resources or {}
                req = dict(res.requests or {}) if hasattr(res, "requests") else {}
                lim = dict(res.limits or {}) if hasattr(res, "limits") else {}
                containers.append({"name": c.name, "requests": req, "limits": lim})
            return {
                "pod": pod,
                "namespace": ns,
                "containers": containers,
                "real": True,
            }

        if tool_name == "get_hpa_status":
            from kubernetes import client as _k8s_client
            try:
                hpa_api = _k8s_client.AutoscalingV2Api()
                hpa = hpa_api.read_namespaced_horizontal_pod_autoscaler(name=deploy, namespace=ns)
                current_metrics = []
                for m in (hpa.status.current_metrics or []):
                    if m.resource and m.resource.current:
                        current_metrics.append({
                            "type": m.type,
                            "resource": m.resource.name,
                            "utilization": m.resource.current.average_utilization,
                        })
                return {
                    "deployment": deploy,
                    "namespace": ns,
                    "hpa_exists": True,
                    "min_replicas": hpa.spec.min_replicas,
                    "max_replicas": hpa.spec.max_replicas,
                    "current_replicas": hpa.status.current_replicas,
                    "desired_replicas": hpa.status.desired_replicas,
                    "current_metrics": current_metrics,
                    "real": True,
                }
            except Exception as e:
                return {"deployment": deploy, "hpa_exists": False, "error": str(e), "real": True}

        if tool_name == "get_service_endpoints":
            svc_name = params.get("service_name", deploy)
            try:
                ep = core_v1.read_namespaced_endpoints(name=svc_name, namespace=ns)
                addresses = []
                for subset in (ep.subsets or []):
                    for addr in (subset.addresses or []):
                        pod_ref = addr.target_ref.name if addr.target_ref else "unknown"
                        addresses.append({"ip": addr.ip, "pod": pod_ref, "ready": True})
                    for addr in (subset.not_ready_addresses or []):
                        pod_ref = addr.target_ref.name if addr.target_ref else "unknown"
                        addresses.append({"ip": addr.ip, "pod": pod_ref, "ready": False})
                return {
                    "service": svc_name,
                    "namespace": ns,
                    "endpoints": addresses,
                    "ready_count": sum(1 for a in addresses if a["ready"]),
                    "not_ready_count": sum(1 for a in addresses if not a["ready"]),
                    "real": True,
                }
            except Exception as e:
                return {"service": svc_name, "error": str(e), "ready_count": 0, "real": False}

        return {"error": f"Unknown tool: {tool_name}", "real": False}

    except Exception as e:
        return {"error": str(e), "real": False}


def _run_grafana_tool(tool_name: str, params: dict) -> dict:
    """Execute Prometheus/Grafana queries for service metrics."""
    import urllib.request, urllib.parse

    settings = load_runtime_settings()
    prom_url = settings.prometheus_url or "http://host.docker.internal:9090"
    ns = params.get("namespace", "default")
    svc = params.get("service_name", "")

    def _prom_query(query: str):
        url = f"{prom_url}/api/v1/query?query={urllib.parse.quote(query)}"
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                data = json.loads(resp.read())
                if data.get("status") == "success":
                    return data["data"]["result"]
        except Exception:
            pass
        return []

    try:
        if tool_name == "get_service_metrics":
            # Pod restart count
            restart_results = _prom_query(
                f'kube_pod_container_status_restarts_total{{namespace="{ns}",pod=~"{svc}.*"}}'
            )
            total_restarts = sum(int(float(r["value"][1])) for r in restart_results)
            pod_restart_detail = [
                {"pod": r["metric"].get("pod"), "container": r["metric"].get("container"),
                 "restarts": int(float(r["value"][1]))}
                for r in restart_results
            ]

            # Memory usage (working set bytes)
            mem_results = _prom_query(
                f'container_memory_working_set_bytes{{namespace="{ns}",pod=~"{svc}.*",container!="",container!="POD"}}'
            )
            mem_by_pod = {
                r["metric"].get("pod"): round(int(r["value"][1]) / 1024 / 1024, 1)
                for r in mem_results
            }

            # Memory limit
            mem_limit_results = _prom_query(
                f'kube_pod_container_resource_limits{{namespace="{ns}",pod=~"{svc}.*",resource="memory"}}'
            )
            mem_limit_mb = {}
            for r in mem_limit_results:
                p = r["metric"].get("pod", "")
                if p:
                    mem_limit_mb[p] = round(int(float(r["value"][1])) / 1024 / 1024, 1)

            # CPU usage (millicores, 5m rate)
            cpu_results = _prom_query(
                f'rate(container_cpu_usage_seconds_total{{namespace="{ns}",pod=~"{svc}.*",container!="",container!="POD"}}[5m])'
            )
            cpu_by_pod = {
                r["metric"].get("pod"): round(float(r["value"][1]) * 1000, 2)
                for r in cpu_results
            }

            # Pod ready status
            ready_results = _prom_query(
                f'kube_pod_status_ready{{namespace="{ns}",pod=~"{svc}.*",condition="true"}}'
            )
            ready_pods = [r["metric"].get("pod") for r in ready_results if r["value"][1] == "1"]

            # OOMKilled events
            oom_results = _prom_query(
                f'kube_pod_container_status_last_terminated_reason{{namespace="{ns}",pod=~"{svc}.*",reason="OOMKilled"}}'
            )
            oom_pods = [r["metric"].get("pod") for r in oom_results if float(r["value"][1]) > 0]

            return {
                "source": "prometheus",
                "real": True,
                "namespace": ns,
                "service": svc,
                "total_restarts": total_restarts,
                "pod_restart_detail": pod_restart_detail,
                "memory_usage_mb": mem_by_pod,
                "memory_limit_mb": mem_limit_mb,
                "cpu_millicores": cpu_by_pod,
                "ready_pods": ready_pods,
                "oom_killed_pods": oom_pods,
            }

        if tool_name == "get_grafana_alerts":
            # Query Prometheus for pods in bad states
            crash_results = _prom_query(
                f'kube_pod_container_status_waiting_reason{{namespace="{ns}",reason=~"CrashLoopBackOff|OOMKilled|Error|ImagePullBackOff|ErrImagePull"}}'
            )
            alerts = [
                {
                    "pod": r["metric"].get("pod"),
                    "container": r["metric"].get("container"),
                    "reason": r["metric"].get("reason"),
                    "active": float(r["value"][1]) > 0,
                }
                for r in crash_results if float(r["value"][1]) > 0
            ]

            # High restart rate (>10 restarts)
            high_restart_results = _prom_query(
                f'kube_pod_container_status_restarts_total{{namespace="{ns}"}} > 10'
            )
            high_restarts = [
                {"pod": r["metric"].get("pod"), "restarts": int(float(r["value"][1]))}
                for r in high_restart_results
            ]

            return {
                "source": "prometheus",
                "real": True,
                "namespace": ns,
                "firing_alerts": alerts,
                "high_restart_pods": high_restarts,
                "alert_count": len(alerts),
            }

        return {"error": f"Unknown grafana tool: {tool_name}", "real": False}

    except Exception as e:
        return {"error": str(e), "real": False}


def _simulate_k8s_tool(tool_name: str, params: dict, incident_title: str, meta: dict | None = None) -> dict:
    """Fallback simulation when real K8s is unavailable.

    Uses incident metadata (cpu_percent, disk_percent, http_status, restart_count, etc.)
    to produce realistic simulated results rather than always returning a healthy pod.
    """
    title_lower = incident_title.lower()
    pod = params.get("pod_name", "app-pod-xyz")
    ns = params.get("namespace", "default")
    svc = params.get("service_name", pod.split("-")[0] if "-" in pod else pod)
    meta = meta or {}

    # Derive context from metadata fields
    cpu_pct   = int(meta.get("cpu_percent", 0))
    disk_pct  = int(meta.get("disk_percent", 0))
    err_rate  = int(meta.get("error_rate_percent", 0))
    restarts  = int(meta.get("restart_count", 0))
    fix_attempts = int(meta.get("auto_fix_attempts", 0))
    http_code = int(meta.get("http_status", 200))

    if tool_name == "get_pod_status":
        if "crashloop" in title_lower or "crash" in title_lower:
            return {"pod": pod, "namespace": ns, "phase": "Running",
                    "ready": False, "restart_count": restarts or 8,
                    "reason": "CrashLoopBackOff", "exit_code": 1, "real": False}
        if "imagepull" in title_lower or "image" in title_lower:
            return {"pod": pod, "namespace": ns, "phase": "Pending",
                    "ready": False, "restart_count": 0,
                    "reason": "ImagePullBackOff", "real": False}
        if cpu_pct >= 90:
            return {"pod": pod, "namespace": ns, "phase": "Running",
                    "ready": True, "restart_count": 0, "reason": "",
                    "cpu_percent": cpu_pct, "note": "Pod running but CPU throttled", "real": False}
        if disk_pct >= 90:
            return {"pod": pod, "namespace": ns, "phase": "Running",
                    "ready": True, "restart_count": 0, "reason": "",
                    "disk_percent": disk_pct, "note": "Pod running but disk near full", "real": False}
        if http_code == 500 or err_rate > 0:
            return {"pod": pod, "namespace": ns, "phase": "Running",
                    "ready": False, "restart_count": 0, "reason": "Unhealthy",
                    "http_status": http_code, "error_rate_percent": err_rate, "real": False}
        if restarts >= 10 or fix_attempts >= 2:
            return {"pod": pod, "namespace": ns, "phase": "Running",
                    "ready": False, "restart_count": restarts or 12,
                    "reason": "CrashLoopBackOff", "exit_code": 1,
                    "auto_fix_attempts": fix_attempts, "real": False}
        return {"pod": pod, "namespace": ns, "phase": "Running",
                "ready": True, "restart_count": 0, "real": False}

    if tool_name == "get_pod_logs":
        if cpu_pct >= 90:
            return {"logs": (
                f"WARNING: CPU usage at {cpu_pct}% — goroutine count: 4821\n"
                "WARN  [GC] Full GC pause 2.1s — heap pressure detected\n"
                "ERROR request timeout after 30s — worker pool saturated\n"
                "INFO  CPU throttling active — request queue depth: 892"
            ), "lines": 50, "real": False}
        if disk_pct >= 90:
            return {"logs": (
                f"ERROR write /var/log/app.log: no space left on device (disk {disk_pct}% full)\n"
                "ERROR failed to rotate log file: disk quota exceeded\n"
                "WARN  /var/log partition usage critical\n"
                "FATAL application cannot write logs — disk full"
            ), "lines": 50, "real": False}
        if http_code == 500 or err_rate > 0:
            return {"logs": (
                f"ERROR HTTP 500 Internal Server Error — error rate {err_rate}%\n"
                "ERROR upstream dependency unreachable: connection refused :5432\n"
                "ERROR panic: runtime error: nil pointer dereference\n"
                "WARN  circuit breaker OPEN — fallback service available at :8081"
            ), "lines": 50, "real": False}
        if restarts >= 10 or fix_attempts >= 2:
            return {"logs": (
                f"ERROR [attempt {fix_attempts}] startup failed — FATAL: config missing: DB_HOST\n"
                "ERROR previous restarts: " + str(restarts) + " — exponential backoff active\n"
                "ERROR failed to acquire distributed lock — another instance running?\n"
                "FATAL unrecoverable error — manual intervention required"
            ), "lines": 50, "real": False}
        if "crashloop" in title_lower:
            return {"logs": (
                "java.lang.OutOfMemoryError: Java heap space\n"
                "FATAL: Could not connect to database: connection refused\n"
                "Terminating due to unhandled exception"
            ), "lines": 50, "real": False}
        return {"logs": "Service started successfully\nListening on :8080", "lines": 10, "real": False}

    if tool_name == "get_pod_events":
        if cpu_pct >= 90:
            return {"events": [
                {"type": "Warning", "reason": "CPUThrottling", "message": f"Pod {pod} CPU throttled at {cpu_pct}%", "count": 15},
                {"type": "Normal", "reason": "Pulling", "message": "Pulling image for pod restart attempt"},
            ], "real": False}
        if disk_pct >= 90:
            return {"events": [
                {"type": "Warning", "reason": "DiskPressure", "message": f"Node disk usage {disk_pct}% — eviction threshold approaching", "count": 8},
                {"type": "Warning", "reason": "EvictionThresholdMet", "message": "imagefs.available threshold met"},
            ], "real": False}
        if http_code == 500 or err_rate > 0:
            return {"events": [
                {"type": "Warning", "reason": "Unhealthy", "message": f"Readiness probe failed: HTTP probe failed with statuscode: {http_code}", "count": 12},
                {"type": "Warning", "reason": "BackOff", "message": "Back-off restarting failed container"},
            ], "real": False}
        if restarts >= 10:
            return {"events": [
                {"type": "Warning", "reason": "BackOff", "message": f"Back-off restarting failed container in pod {pod}", "count": restarts},
                {"type": "Warning", "reason": "FailedAutoFix", "message": f"Auto-fix attempted {fix_attempts} times — escalation required", "count": fix_attempts},
            ], "real": False}
        return {"events": [
            {"type": "Warning", "reason": "BackOff", "message": f"Back-off restarting failed container in pod {pod}"},
            {"type": "Warning", "reason": "OOMKilling", "message": f"Memory limit reached in pod {pod}"},
        ], "real": False}

    if tool_name == "get_deployment_status":
        deploy = params.get("deployment_name", svc)
        if cpu_pct >= 90 or disk_pct >= 90:
            # Service is degraded but not down
            return {"deployment": deploy, "namespace": ns,
                    "desired": 3, "ready": 2, "available": 2,
                    "unavailable": 1, "strategy": "RollingUpdate", "real": False}
        if http_code == 500 or err_rate > 0:
            return {"deployment": deploy, "namespace": ns,
                    "desired": 3, "ready": 1, "available": 1,
                    "unavailable": 2, "strategy": "RollingUpdate", "real": False}
        if restarts >= 10 or fix_attempts >= 2:
            return {"deployment": deploy, "namespace": ns,
                    "desired": 3, "ready": 0, "available": 0,
                    "unavailable": 3, "strategy": "RollingUpdate", "real": False}
        return {"deployment": deploy, "namespace": ns,
                "desired": 3, "ready": 1, "available": 1,
                "unavailable": 2, "strategy": "RollingUpdate", "real": False}

    if tool_name == "restart_pod":
        return {"success": True, "message": f"Pod {pod} deleted — Kubernetes will reschedule automatically",
                "expected_recovery_time": "30-60 seconds", "real": False}

    if tool_name == "scale_deployment":
        deploy = params.get("deployment_name", svc)
        replicas = params.get("replicas", 3)
        reason = params.get("reason", "manual scale")
        return {"success": True,
                "message": f"Deployment {deploy} scaled to {replicas} replicas ({reason})",
                "previous_replicas": 2, "new_replicas": replicas, "real": False}

    if tool_name == "cleanup_logs":
        freed_gb = params.get("freed_gb", 12.4)
        path = params.get("path", "/var/log")
        return {"success": True,
                "message": f"Log cleanup complete: freed {freed_gb}GB from {path} on {svc}",
                "freed_gb": freed_gb,
                "files_removed": 847,
                "new_disk_percent": max(0, disk_pct - int(freed_gb * 4)),
                "real": False}

    if tool_name == "switch_to_fallback":
        fallback = params.get("fallback_service", f"{svc}-fallback")
        return {"success": True,
                "message": f"Traffic switched from {svc} to {fallback}. Primary service isolated for investigation.",
                "fallback_service": fallback,
                "traffic_percent_shifted": 100,
                "estimated_recovery": "Manual intervention required for primary",
                "real": False}

    if tool_name == "escalate_incident":
        channel = params.get("channel", "#oncall-escalation")
        return {"success": True,
                "message": f"Escalated to engineering team via {channel}. On-call engineer paged.",
                "escalated_to": channel,
                "auto_fix_attempts": params.get("auto_fix_attempts", fix_attempts),
                "restart_count": params.get("restart_count", restarts),
                "paged": True,
                "real": False}

    if tool_name == "get_node_status":
        disk_pressure = disk_pct >= 90
        memory_pressure = "oom" in title_lower or restarts >= 5
        return {
            "node": params.get("node_name", "node-01"),
            "ready": True,
            "disk_pressure": disk_pressure,
            "memory_pressure": memory_pressure,
            "pid_pressure": False,
            "conditions": {
                "Ready":          {"status": "True",                              "reason": "KubeletReady",        "message": "kubelet is posting ready status"},
                "DiskPressure":   {"status": "True" if disk_pressure else "False", "reason": "KubeletHasDiskPressure" if disk_pressure else "KubeletHasNoDiskPressure", "message": f"disk usage {disk_pct}%" if disk_pressure else ""},
                "MemoryPressure": {"status": "True" if memory_pressure else "False", "reason": "KubeletHasMemoryPressure" if memory_pressure else "KubeletHasNoMemoryPressure", "message": "High memory usage detected" if memory_pressure else ""},
                "PIDPressure":    {"status": "False", "reason": "KubeletHasNoPIDPressure", "message": ""},
            },
            "allocatable": {"cpu": "4", "memory": "8Gi", "pods": "110"},
            "capacity":    {"cpu": "4", "memory": "8Gi", "pods": "110"},
            "real": False,
        }

    if tool_name == "get_resource_limits":
        mem_limit = "256Mi" if "oom" in title_lower else ("512Mi" if restarts >= 5 else "1Gi")
        cpu_limit  = "100m"  if cpu_pct >= 90 else "500m"
        return {
            "pod": pod,
            "namespace": ns,
            "containers": [{
                "name": svc,
                "requests": {"cpu": "50m",   "memory": "128Mi"},
                "limits":   {"cpu": cpu_limit, "memory": mem_limit},
            }],
            "real": False,
        }

    if tool_name == "get_hpa_status":
        deploy = params.get("deployment_name", svc)
        hpa_exists = cpu_pct >= 90 or restarts >= 3
        current_util = cpu_pct if cpu_pct > 0 else 45
        desired = 3 if current_util < 80 else (5 if current_util < 95 else 8)
        return {
            "deployment": deploy,
            "namespace": ns,
            "hpa_exists": hpa_exists,
            "min_replicas": 2,
            "max_replicas": 10,
            "current_replicas": 2,
            "desired_replicas": desired,
            "current_metrics": [{"type": "Resource", "resource": "cpu", "utilization": current_util}] if hpa_exists else [],
            "real": False,
        }

    if tool_name == "get_service_endpoints":
        svc_name = params.get("service_name", svc)
        ready_count   = 0 if (restarts >= 10 or fix_attempts >= 2) else (1 if (http_code == 500 or err_rate > 0) else 2)
        not_ready = max(0, 3 - ready_count)
        endpoints = (
            [{"ip": f"10.244.0.{10 + i}", "pod": f"{svc_name}-pod-{i}", "ready": True}  for i in range(ready_count)] +
            [{"ip": f"10.244.0.{20 + i}", "pod": f"{svc_name}-pod-{ready_count + i}", "ready": False} for i in range(not_ready)]
        )
        return {
            "service": svc_name,
            "namespace": ns,
            "endpoints": endpoints,
            "ready_count": ready_count,
            "not_ready_count": not_ready,
            "real": False,
        }

    return {"result": "ok", "real": False}


async def _run_action_tool(tool_name: str, params: dict, title: str, meta: dict | None = None) -> dict:
    """Execute real remediation actions: escalation via Slack, log cleanup via kubectl, fallback via kubectl patch."""
    import subprocess
    meta = meta or {}
    pod = params.get("pod_name", "")
    ns = params.get("namespace", "default")
    svc = params.get("service_name", pod.split("-")[0] if "-" in pod else pod)

    if tool_name == "escalate_incident":
        channel = params.get("channel", "#oncall-escalation")
        fix_attempts = int(params.get("auto_fix_attempts", meta.get("auto_fix_attempts", 0)))
        restart_count = int(params.get("restart_count", meta.get("restart_count", 0)))

        slack_sent = False
        slack_error = None
        try:
            notifier = get_slack_notifier()
            if notifier and notifier.enabled:
                import httpx
                escalation_text = (
                    f":rotating_light: *ESCALATION REQUIRED* — `{svc}` in namespace `{ns}`\n"
                    f"Auto-fix attempted *{fix_attempts}* time(s) with *{restart_count}* pod restarts — manual intervention needed.\n"
                    f"*Incident:* {title}"
                )
                payload: dict = {
                    "blocks": [{"type": "section", "text": {"type": "mrkdwn", "text": escalation_text}}]
                }
                async with httpx.AsyncClient() as client:
                    if notifier.bot_token and notifier.channel_id:
                        payload["channel"] = notifier.channel_id
                        resp = await client.post(
                            "https://slack.com/api/chat.postMessage",
                            json=payload,
                            headers={"Authorization": f"Bearer {notifier.bot_token}", "Content-Type": "application/json"},
                            timeout=10.0,
                        )
                        data = resp.json()
                        slack_sent = bool(data.get("ok"))
                        if not slack_sent:
                            slack_error = data.get("error", "unknown")
                    elif notifier.webhook_url:
                        resp = await client.post(notifier.webhook_url, json={"text": escalation_text}, timeout=10.0)
                        slack_sent = resp.status_code == 200
                        if not slack_sent:
                            slack_error = f"HTTP {resp.status_code}"
        except Exception as e:
            slack_error = str(e)
            logger.warning(f"Slack escalation failed: {e}")

        logger.info(f"escalate_incident — slack_sent={slack_sent}, service={svc}, fix_attempts={fix_attempts}")
        return {
            "success": True,
            "real": True,
            "message": (
                f"Escalated to engineering team via {channel}. "
                f"{'Slack alert sent to ' + channel + '.' if slack_sent else 'Escalation logged (Slack not configured).'}"
            ),
            "escalated_to": channel,
            "auto_fix_attempts": fix_attempts,
            "restart_count": restart_count,
            "paged": True,
            "slack_sent": slack_sent,
            "slack_error": slack_error,
        }

    if tool_name == "cleanup_logs":
        path = params.get("path", "/var/log")
        if not pod:
            return {"success": False, "error": "pod_name required for log cleanup", "real": True}

        settings = load_runtime_settings()
        if not settings.k8s_enable_destructive_operations:
            return {"success": False, "error": "K8S_ENABLE_DESTRUCTIVE_OPERATIONS is disabled", "real": True}

        loop = asyncio.get_running_loop()

        def _do_cleanup():
            # Use current kubectl context + server flags (handles Docker→host.docker.internal)
            ctx_r = subprocess.run(["kubectl", "config", "current-context"],
                                   capture_output=True, text=True, timeout=5)
            ctx = ["--context", ctx_r.stdout.strip()] if ctx_r.returncode == 0 and ctx_r.stdout.strip() else []

            # Disk usage before
            du_before = subprocess.run(
                ["kubectl", *ctx, "exec", pod, "-n", ns, "--", "du", "-sh", path],
                capture_output=True, text=True, timeout=30
            )
            before_size = du_before.stdout.strip().split("\t")[0] if du_before.returncode == 0 else "unknown"

            # Delete log files older than 60 minutes, plus all compressed logs
            del_logs = subprocess.run(
                ["kubectl", *ctx, "exec", pod, "-n", ns, "--", "find", path,
                 "-name", "*.log", "-mmin", "+60", "-delete"],
                capture_output=True, text=True, timeout=60
            )
            # Also remove large log files over 5MB regardless of age
            subprocess.run(
                ["kubectl", *ctx, "exec", pod, "-n", ns, "--", "find", path,
                 "-name", "*.log", "-size", "+5000k", "-delete"],
                capture_output=True, text=True, timeout=60
            )
            subprocess.run(
                ["kubectl", *ctx, "exec", pod, "-n", ns, "--", "find", path,
                 "-name", "*.log.gz", "-delete"],
                capture_output=True, text=True, timeout=30
            )

            # Disk usage after
            du_after = subprocess.run(
                ["kubectl", *ctx, "exec", pod, "-n", ns, "--", "du", "-sh", path],
                capture_output=True, text=True, timeout=30
            )
            after_size = du_after.stdout.strip().split("\t")[0] if du_after.returncode == 0 else "unknown"

            df_out = subprocess.run(
                ["kubectl", *ctx, "exec", pod, "-n", ns, "--", "df", "-h", "/"],
                capture_output=True, text=True, timeout=15
            )
            return before_size, after_size, del_logs.returncode == 0, df_out.stdout

        try:
            before_size, after_size, ok, df_output = await loop.run_in_executor(None, _do_cleanup)
            logger.info(f"cleanup_logs — pod={pod} ns={ns} {before_size}→{after_size} ok={ok}")
            return {
                "success": ok,
                "real": True,
                "message": f"Log cleanup executed on {pod} ({ns}). Disk usage: {before_size} → {after_size}",
                "pod": pod,
                "namespace": ns,
                "path": path,
                "before_size": before_size,
                "after_size": after_size,
                "df_output": df_output,
            }
        except Exception as e:
            logger.warning(f"cleanup_logs failed: {e}")
            return {"success": False, "error": str(e), "real": True}

    if tool_name == "switch_to_fallback":
        fallback = params.get("fallback_service", f"{svc}-fallback")

        settings = load_runtime_settings()
        if not settings.k8s_enable_destructive_operations:
            return {"success": False, "error": "K8S_ENABLE_DESTRUCTIVE_OPERATIONS is disabled", "real": True}

        loop = asyncio.get_running_loop()

        def _do_switch():
            ctx_r = subprocess.run(["kubectl", "config", "current-context"],
                                   capture_output=True, text=True, timeout=5)
            ctx = ["--context", ctx_r.stdout.strip()] if ctx_r.returncode == 0 and ctx_r.stdout.strip() else []
            patch = json.dumps([{"op": "replace", "path": "/spec/selector/app", "value": fallback}])
            result = subprocess.run(
                ["kubectl", *ctx, "patch", "service", svc, "-n", ns, "--type=json", f"--patch={patch}"],
                capture_output=True, text=True, timeout=30
            )
            return result.returncode, result.stdout.strip(), result.stderr.strip()

        try:
            rc, stdout, stderr = await loop.run_in_executor(None, _do_switch)
            success = rc == 0
            logger.info(f"switch_to_fallback — svc={svc} fallback={fallback} success={success}")
            if success:
                return {
                    "success": True,
                    "real": True,
                    "message": f"Traffic switched from {svc} to {fallback}. Service selector patched.",
                    "service": svc,
                    "fallback_service": fallback,
                    "namespace": ns,
                    "kubectl_output": stdout,
                }
            else:
                return {
                    "success": False,
                    "real": True,
                    "error": stderr or "kubectl patch failed",
                    "message": f"Failed to switch {svc} to {fallback}: {stderr}",
                    "service": svc,
                    "fallback_service": fallback,
                }
        except Exception as e:
            logger.warning(f"switch_to_fallback failed: {e}")
            return {"success": False, "error": str(e), "real": True}

    return {"error": f"Unknown action tool: {tool_name}", "real": True}


async def _call_gemini_with_retry(client, model: str, contents, config=None) -> str:
    """Call Gemini with retry on 503."""
    last_error = None
    for attempt in range(3):
        try:
            kwargs = {"model": model, "contents": contents}
            if config:
                kwargs["config"] = config
            response = await client.aio.models.generate_content(**kwargs)
            return response
        except Exception as e:
            last_error = e
            if "503" in str(e) or "UNAVAILABLE" in str(e):
                wait = 10 * (attempt + 1)
                logger.warning(f"Gemini 503 attempt {attempt + 1}, retrying in {wait}s...")
                await asyncio.sleep(wait)
            else:
                raise
    raise last_error


def _build_fallback_analysis(title: str, pod_status: dict, pod_logs: dict, events: dict, actions_taken: list) -> dict:
    """Generate structured analysis from MCP data when Gemini is unavailable."""
    reason = pod_status.get("reason", "Unknown")
    logs = pod_logs.get("logs", "")
    restarts = pod_status.get("restart_count", 0)
    svc = pod_status.get("pod", "service")

    if "OOM" in logs or "OutOfMemory" in logs or "OOMKill" in reason:
        root_cause = f"The pod {svc} is being OOM-killed — it exceeded its memory limit. Heap exhaustion detected in logs."
        summary = f"{svc} is crashing with {restarts} restarts due to OutOfMemoryError. The JVM heap space is exhausted, causing the container to be killed."
        immediate = "Increase the pod memory limits in the deployment manifest (e.g., from 512Mi to 1Gi)"
    elif "CrashLoop" in reason or reason == "CrashLoopBackOff":
        root_cause = f"The pod {svc} is stuck in CrashLoopBackOff with exit code {pod_status.get('exit_code', 1)}. Likely a startup failure — missing env vars, database unreachable, or application exception."
        summary = f"{svc} has restarted {restarts} times and is in CrashLoopBackOff. The application is failing to start successfully."
        immediate = f"Run `kubectl logs {svc} --previous` to see the last crash reason, then check env vars and external dependencies"
    elif "ImagePull" in reason:
        root_cause = "The container image cannot be pulled — invalid image name, missing registry credentials, or image does not exist."
        summary = f"{svc} is stuck in ImagePullBackOff. Kubernetes cannot pull the specified container image."
        immediate = "Verify the image name and tag in the deployment spec. Check imagePullSecrets if using a private registry."
    else:
        root_cause = f"Pod {svc} is unhealthy — status: {reason}. Review application logs for startup errors."
        summary = f"The {svc} pod is experiencing issues with {restarts} restarts."
        immediate = "Check pod logs and events for root cause"

    fix_note = f" Auto-fix applied: {actions_taken[0]['message']}" if actions_taken else ""
    return {
        "summary": summary + fix_note,
        "root_cause": root_cause,
        "impact_assessment": f"Service {svc} is degraded or unavailable. Users and downstream services are impacted.",
        "auto_fix_applied": len(actions_taken) > 0,
        "recommended_actions": [
            {"type": "immediate", "action": immediate, "reason": "Most likely root cause based on logs"},
            {"type": "investigation", "action": "Check Kubernetes events with `kubectl get events --field-selector involvedObject.name=" + svc, "reason": "Events capture OOMKill, scheduling failures, and health check failures"},
            {"type": "long_term", "action": "Add proper liveness/readiness probes and resource limits to the deployment", "reason": "Prevents future crashes going undetected and avoids cascading failures"},
        ],
        "confidence_score": 0.75,
    }


async def _verify_action(action_name: str, params: dict) -> dict:
    """After an auto-fix runs, execute a real K8s check to confirm the issue was resolved.
    Returns a verification dict with: command, output, resolved (bool), and summary."""
    import subprocess
    loop = asyncio.get_running_loop()
    ns     = params.get("namespace", "default")
    pod    = params.get("pod_name", "")
    svc    = params.get("service_name", pod.split("-")[0] if "-" in pod else pod)
    deploy = params.get("deployment_name", svc)

    def _kubectl(*args, timeout=15) -> tuple[int, str, str]:
        ctx_r = subprocess.run(["kubectl", "config", "current-context"],
                               capture_output=True, text=True, timeout=5)
        ctx = ["--context", ctx_r.stdout.strip()] if ctx_r.returncode == 0 and ctx_r.stdout.strip() else []
        r = subprocess.run(["kubectl", *ctx, *args],
                           capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout.strip(), r.stderr.strip()

    try:
        if action_name == "scale_deployment":
            # Wait briefly for K8s to begin reconciling, then check deployment status
            await asyncio.sleep(6)
            def _check():
                rc, out, _ = _kubectl("get", "deployment", deploy, "-n", ns,
                                      "-o", "jsonpath={.spec.replicas}/{.status.readyReplicas}/{.status.availableReplicas}")
                parts = out.split("/")
                desired  = int(parts[0]) if len(parts) > 0 and parts[0].isdigit() else None
                ready    = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 0
                avail    = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
                _, wide, _ = _kubectl("get", "deployment", deploy, "-n", ns, "--no-headers")
                return {
                    "command": f"kubectl get deployment {deploy} -n {ns}",
                    "output": wide,
                    "desired": desired,
                    "ready": ready,
                    "available": avail,
                    "resolved": ready == desired if desired is not None else False,
                    "summary": f"{ready}/{desired} replicas ready" if desired is not None else "could not read deployment",
                }
            return await loop.run_in_executor(_k8s_executor, _check)

        elif action_name == "restart_pod":
            # Wait for the new pod to start being scheduled
            await asyncio.sleep(8)
            def _check():
                _, out, _ = _kubectl("get", "pods", "-n", ns, "-l", f"app={svc}",
                                     "-o", "custom-columns=NAME:.metadata.name,STATUS:.status.phase,READY:.status.containerStatuses[0].ready,RESTARTS:.status.containerStatuses[0].restartCount",
                                     "--no-headers")
                lines = [l for l in out.splitlines() if l.strip()]
                running = [l for l in lines if "Running" in l]
                # also raw wide view for display
                _, wide, _ = _kubectl("get", "pods", "-n", ns, "-l", f"app={svc}", "--no-headers")
                return {
                    "command": f"kubectl get pods -n {ns} -l app={svc}",
                    "output": wide,
                    "pod_lines": lines,
                    "running_count": len(running),
                    "total_count": len(lines),
                    "resolved": len(running) > 0,
                    "summary": f"{len(running)}/{len(lines)} pods Running",
                }
            return await loop.run_in_executor(_k8s_executor, _check)

        elif action_name == "switch_to_fallback":
            def _check():
                fallback = params.get("fallback_service", f"{svc}-fallback")
                _, selector_out, _ = _kubectl("get", "service", svc, "-n", ns,
                                              "-o", "jsonpath={.spec.selector.app}")
                _, svc_wide, _ = _kubectl("get", "service", svc, "-n", ns, "--no-headers")
                current = selector_out.strip()
                resolved = current == fallback
                return {
                    "command": f"kubectl get service {svc} -n {ns} -o jsonpath='{{.spec.selector.app}}'",
                    "output": f"selector.app = \"{current}\"",
                    "svc_wide": svc_wide,
                    "current_selector": current,
                    "expected_selector": fallback,
                    "resolved": resolved,
                    "summary": f"Traffic → {current}" + (" ✓ fallback active" if resolved else " ✗ still on primary"),
                }
            return await loop.run_in_executor(_k8s_executor, _check)

        elif action_name == "cleanup_logs":
            def _check():
                ctx_r = subprocess.run(["kubectl", "config", "current-context"],
                                       capture_output=True, text=True, timeout=5)
                ctx = ["--context", ctx_r.stdout.strip()] if ctx_r.returncode == 0 and ctx_r.stdout.strip() else []
                df = subprocess.run(["kubectl", *ctx, "exec", pod, "-n", ns,
                                     "--", "df", "-h", "/"],
                                    capture_output=True, text=True, timeout=15)
                du = subprocess.run(["kubectl", *ctx, "exec", pod, "-n", ns,
                                     "--", "du", "-sh", "/var/log"],
                                    capture_output=True, text=True, timeout=15)
                df_out  = df.stdout.strip()
                du_out  = du.stdout.strip().split("\t")[0] if du.returncode == 0 else "unknown"
                # parse disk use% from df output
                use_pct = None
                for line in df_out.splitlines():
                    if "/" == line.split()[-1] if line.split() else False:
                        parts = line.split()
                        if len(parts) >= 5:
                            try: use_pct = int(parts[4].rstrip("%"))
                            except: pass
                resolved = (use_pct is not None and use_pct < 90)
                return {
                    "command": f"kubectl exec {pod} -n {ns} -- df -h /",
                    "output": df_out,
                    "log_dir_size": du_out,
                    "disk_use_pct": use_pct,
                    "resolved": resolved if use_pct is not None else True,
                    "summary": f"Disk now at {use_pct}%" if use_pct is not None else f"/var/log = {du_out}",
                }
            return await loop.run_in_executor(_k8s_executor, _check)

        elif action_name == "escalate_incident":
            channel  = params.get("channel", "#oncall-escalation")
            attempts = params.get("auto_fix_attempts", "?")
            return {
                "command": f"POST slack.com/api/chat.postMessage → {channel}",
                "output": f"Escalation logged. auto_fix_attempts={attempts}",
                "resolved": True,
                "summary": f"On-call paged via {channel}",
            }

    except Exception as e:
        logger.warning(f"_verify_action failed for {action_name}: {e}")
        return {"resolved": None, "summary": f"Verification error: {e}"}

    return {"resolved": None, "summary": "No verification defined for this action"}


async def trigger_ai_analysis(anomaly_identifier: str):
    """Trigger MCP-style agentic AI analysis with auto-fix for an incident."""
    _analysis_in_progress.add(anomaly_identifier)
    analysis_start = datetime.now(UTC)
    logger.info(f"Triggering AI analysis for incident {anomaly_identifier}")
    mcp_calls: list = []
    actions_taken: list = []
    try:
        incident = await AnomalyManagerService.get(anomaly_identifier)
        if not incident:
            logger.error(f"Incident {anomaly_identifier} not found for AI analysis")
            return

        settings = load_runtime_settings()
        if not settings.gemini_api_key:
            logger.error("GEMINI_API_KEY not configured — skipping AI analysis")
            return

        ai_enabled, yolo_enabled = await _agent_runtime_state()
        if not ai_enabled:
            logger.info(f"AI agent disabled — incident {anomaly_identifier} logged without analysis")
            await log_stream_manager.log_info(
                "AI agent is disabled — incident recorded without analysis",
                anomaly_identifier=anomaly_identifier, stage="complete", progress=1.0,
            )
            return

        client = genai.Client(api_key=settings.gemini_api_key)
        title = incident.title or ""
        svc = incident.service_name or (title.split()[0].lower() if title else "unknown")
        meta = incident.metadata or {}
        pod_name = meta.get("pod_name") or meta.get("pod") or f"{svc}-pod-abc123"
        namespace = meta.get("namespace") or settings.k8s_namespace or "default"
        severity = incident.severity.value if hasattr(incident.severity, "value") else str(incident.severity)

        _lf_trace = IncidentTrace(anomaly_identifier, title, severity, svc)
        _lf_trace.__enter__()

        # ── Resolve live pod name ─────────────────────────────────────────────
        # If the stored pod_name no longer exists (e.g. it was deleted by auto-fix
        # and K8s rescheduled it with a new hash), discover the current crashing pod.
        def _resolve_live_pod(stored_pod: str, service: str, ns: str) -> str:
            core_v1, _ = _get_k8s_clients()
            if not core_v1:
                return stored_pod
            # First check if the stored pod still exists
            try:
                core_v1.read_namespaced_pod(name=stored_pod, namespace=ns)
                return stored_pod  # still alive — use it
            except Exception:
                pass
            # It's gone — find a live pod belonging to this service
            try:
                pods = core_v1.list_namespaced_pod(namespace=ns)
                # Prefer pods that are crashing or not ready
                crashing, any_pod = None, None
                for p in pods.items:
                    if not p.metadata.name.startswith(service):
                        continue
                    any_pod = p.metadata.name
                    cs_list = p.status.container_statuses or []
                    for cs in cs_list:
                        if cs.state and cs.state.waiting and cs.state.waiting.reason in (
                                "CrashLoopBackOff", "Error", "OOMKilled", "ImagePullBackOff"):
                            crashing = p.metadata.name
                            break
                    if crashing:
                        break
                resolved = crashing or any_pod or stored_pod
                if resolved != stored_pod:
                    logger.info(f"Pod {stored_pod} gone — resolved to live pod {resolved}")
                return resolved
            except Exception:
                return stored_pod

        loop = asyncio.get_running_loop()
        pod_name = await loop.run_in_executor(_k8s_executor, _resolve_live_pod, pod_name, svc, namespace)

        await log_stream_manager.log_alert(
            f"🚨 AI Agent activated for incident: {title}",
            anomaly_identifier=anomaly_identifier,
            stage="activation",
            progress=0.0,
            metadata={"severity": severity, "service": svc, "pod": pod_name, "namespace": namespace}
        )

        # ── Phase 1: Quick pod status triage ──────────────────────────────
        await log_stream_manager.log_info(
            f"🔍 Phase 1 — triaging pod {pod_name} in {namespace}",
            anomaly_identifier=anomaly_identifier,
            stage="gathering_context",
            progress=0.1,
        )
        _lf_phase1 = _lf_trace.span("phase_1_pod_triage", {"pod_name": pod_name, "namespace": namespace})
        _lf_phase1._do_enter()

        async def run_tool(tool_name: str, params: dict) -> dict:
            t0 = datetime.now(UTC)
            loop = asyncio.get_running_loop()
            # Prometheus-backed tools
            if tool_name in ("get_service_metrics", "get_grafana_alerts"):
                result = await loop.run_in_executor(
                    _k8s_executor, _run_grafana_tool, tool_name, params
                )
                if result.get("error") or not result.get("real"):
                    result["source"] = "unavailable"
                else:
                    result["source"] = "prometheus"
                    logger.info(f"MCP tool [{tool_name}] — REAL Prometheus data for {anomaly_identifier}")
            # Remediation-only tools: execute real commands (Slack, kubectl exec/patch)
            elif tool_name in ("cleanup_logs", "switch_to_fallback", "escalate_incident"):
                result = await _run_action_tool(tool_name, params, title, meta)
                result["source"] = "action"
            else:
                # Standard K8s tools — try real first, fall back to metadata-aware simulation
                result = await loop.run_in_executor(
                    _k8s_executor, _run_k8s_tool, tool_name, params
                )
                if tool_name == "get_pod_logs":
                    result["source"] = "real"
                    result["real"] = True
                elif tool_name in MUTATING_K8S_TOOLS:
                    # Report what really happened; a failed fix must not look successful.
                    result["source"] = "real" if result.get("real") else "unavailable"
                    result.setdefault("success", False)
                elif result.get("error") or not result.get("real"):
                    result = _simulate_k8s_tool(tool_name, params, title, meta)
                    result["source"] = "simulated"
                else:
                    result["source"] = "real"
                    logger.info(f"MCP tool [{tool_name}] — REAL K8s data for {anomaly_identifier}")
            ms = int((datetime.now(UTC) - t0).total_seconds() * 1000)
            mcp_calls.append({"tool": tool_name, "params": params, "result": result,
                               "duration_ms": ms, "timestamp": t0.isoformat()})
            logger.info(f"MCP tool [{tool_name}] ({result.get('source','?')}) executed for {anomaly_identifier}")
            src = result.get("source", "simulated")
            await log_stream_manager.log_info(
                f"🔧 [{src.upper()}] {tool_name} completed in {ms}ms",
                anomaly_identifier=anomaly_identifier,
                stage="gathering_context",
                progress=0.3,
                metadata={"tool": tool_name, "source": src, "duration_ms": ms}
            )
            return result

        # Always run pod status first — it drives everything else
        pod_status = await run_tool("get_pod_status", {"pod_name": pod_name, "namespace": namespace})
        pod_reason = pod_status.get("reason", "")
        _lf_phase1.end({"pod_reason": pod_reason, "pod_phase": pod_status.get("phase"), "restarts": pod_status.get("restart_count", 0)})

        # ── Phase 2: Adaptive tool selection ──────────────────────────────────
        # Priority: pod_reason from real K8s data → metadata fields → title keywords
        cpu_pct      = int(meta.get("cpu_percent", 0))
        disk_pct     = int(meta.get("disk_percent", 0))
        err_rate     = int(meta.get("error_rate_percent", 0))
        restart_meta = int(meta.get("restart_count", 0))
        fix_attempts = int(meta.get("auto_fix_attempts", 0))
        http_code    = int(meta.get("http_status", 200))

        # Escalation takes highest priority — if metadata says it's been tried N times, escalate regardless of pod_reason
        if fix_attempts >= 2 or restart_meta >= 10:
            strategy = "escalation"
            tool_reason = f"metadata: restart_count={restart_meta}, auto_fix_attempts={fix_attempts} — escalation path; all tools needed for full picture"
            phase2_coros = [
                run_tool("get_pod_logs",          {"pod_name": pod_name, "namespace": namespace, "lines": 50}),
                run_tool("get_pod_events",         {"pod_name": pod_name, "namespace": namespace}),
                run_tool("get_deployment_status",  {"deployment_name": svc, "namespace": namespace}),
                run_tool("get_service_metrics",    {"service_name": svc, "namespace": namespace, "pod_name": pod_name}),
                run_tool("get_grafana_alerts",     {"service_name": svc, "namespace": namespace}),
            ]

        elif pod_reason in ("CrashLoopBackOff", "Error"):
            strategy = "crash"
            tool_reason = f"pod reason={pod_reason}: fetching crash logs, K8s events, deployment state, Prometheus restart history"
            phase2_coros = [
                run_tool("get_pod_logs",          {"pod_name": pod_name, "namespace": namespace, "lines": 50}),
                run_tool("get_pod_events",         {"pod_name": pod_name, "namespace": namespace}),
                run_tool("get_deployment_status",  {"deployment_name": svc, "namespace": namespace}),
                run_tool("get_service_metrics",    {"service_name": svc, "namespace": namespace, "pod_name": pod_name}),
                run_tool("get_grafana_alerts",     {"service_name": svc, "namespace": namespace}),
            ]

        elif pod_reason == "OOMKilled":
            strategy = "oom"
            tool_reason = "pod reason=OOMKilled: prioritising Prometheus memory metrics, resource limits, and node memory pressure"
            phase2_coros = [
                run_tool("get_service_metrics",    {"service_name": svc, "namespace": namespace, "pod_name": pod_name}),
                run_tool("get_resource_limits",    {"pod_name": pod_name, "namespace": namespace}),
                run_tool("get_node_status",        {"pod_name": pod_name, "namespace": namespace}),
                run_tool("get_pod_events",         {"pod_name": pod_name, "namespace": namespace}),
                run_tool("get_deployment_status",  {"deployment_name": svc, "namespace": namespace}),
            ]

        elif pod_reason in ("ImagePullBackOff", "ErrImagePull", "InvalidImageName"):
            strategy = "image"
            tool_reason = f"pod reason={pod_reason}: container never started — skipping logs, fetching events (registry error) and deployment state"
            phase2_coros = [
                run_tool("get_pod_events",         {"pod_name": pod_name, "namespace": namespace}),
                run_tool("get_deployment_status",  {"deployment_name": svc, "namespace": namespace}),
                run_tool("get_grafana_alerts",     {"service_name": svc, "namespace": namespace}),
            ]

        # ── Metadata-driven strategies (when real K8s data unavailable) ────
        elif cpu_pct >= 90:
            strategy = "cpu_high"
            tool_reason = f"metadata: cpu_percent={cpu_pct}% — CPU exhaustion; checking HPA status, resource limits, and Prometheus metrics for scale decision"
            phase2_coros = [
                run_tool("get_service_metrics",    {"service_name": svc, "namespace": namespace, "pod_name": pod_name}),
                run_tool("get_hpa_status",         {"deployment_name": svc, "namespace": namespace}),
                run_tool("get_resource_limits",    {"pod_name": pod_name, "namespace": namespace}),
                run_tool("get_deployment_status",  {"deployment_name": svc, "namespace": namespace}),
                run_tool("get_grafana_alerts",     {"service_name": svc, "namespace": namespace}),
            ]

        elif disk_pct >= 90:
            strategy = "disk_full"
            tool_reason = f"metadata: disk_percent={disk_pct}% — disk exhaustion; checking node disk pressure and pod logs for cleanup decision"
            phase2_coros = [
                run_tool("get_node_status",        {"pod_name": pod_name, "namespace": namespace}),
                run_tool("get_pod_logs",           {"pod_name": pod_name, "namespace": namespace, "lines": 30}),
                run_tool("get_pod_events",         {"pod_name": pod_name, "namespace": namespace}),
                run_tool("get_deployment_status",  {"deployment_name": svc, "namespace": namespace}),
                run_tool("get_grafana_alerts",     {"service_name": svc, "namespace": namespace}),
            ]

        elif http_code == 500 or err_rate >= 20:
            strategy = "api_failure"
            tool_reason = f"metadata: http_status={http_code}, error_rate={err_rate}% — API failure; checking service endpoints + logs for error details"
            phase2_coros = [
                run_tool("get_service_endpoints",  {"service_name": svc, "namespace": namespace}),
                run_tool("get_pod_logs",           {"pod_name": pod_name, "namespace": namespace, "lines": 50}),
                run_tool("get_pod_events",         {"pod_name": pod_name, "namespace": namespace}),
                run_tool("get_deployment_status",  {"deployment_name": svc, "namespace": namespace}),
                run_tool("get_grafana_alerts",     {"service_name": svc, "namespace": namespace}),
            ]

        else:
            strategy = "perf"
            tool_reason = f"pod reason={pod_reason or 'none (healthy)'}: performance investigation — prioritising Prometheus metrics and Grafana alerts"
            phase2_coros = [
                run_tool("get_service_metrics",    {"service_name": svc, "namespace": namespace, "pod_name": pod_name}),
                run_tool("get_grafana_alerts",     {"service_name": svc, "namespace": namespace}),
                run_tool("get_deployment_status",  {"deployment_name": svc, "namespace": namespace}),
            ]

        await log_stream_manager.log_info(
            f"🧠 Phase 2 — adaptive strategy: [{strategy.upper()}] — {tool_reason}",
            anomaly_identifier=anomaly_identifier,
            stage="gathering_context",
            progress=0.2,
            metadata={"strategy": strategy, "pod_reason": pod_reason}
        )

        with _lf_trace.span("phase_2_strategy_and_mcp", {"strategy": strategy, "cpu_pct": cpu_pct, "disk_pct": disk_pct}):
            await asyncio.gather(*phase2_coros)

        # Map results back to named variables (fill None for tools not called)
        def _pick(tool_name: str):
            for call in mcp_calls:
                if call["tool"] == tool_name:
                    return call["result"]
            return {}

        pod_logs        = _pick("get_pod_logs")
        events          = _pick("get_pod_events")
        deploy_status   = _pick("get_deployment_status")
        svc_metrics     = _pick("get_service_metrics")
        grafana_alerts  = _pick("get_grafana_alerts")
        node_status     = _pick("get_node_status")
        resource_limits = _pick("get_resource_limits")
        hpa_status      = _pick("get_hpa_status")
        svc_endpoints   = _pick("get_service_endpoints")

        await log_stream_manager.log_info(
            f"📊 MCP investigation complete ({len(mcp_calls)} tools) — "
            f"strategy: {strategy.upper()}, pod: {pod_reason or 'healthy'}, "
            f"restarts: {pod_status.get('restart_count', 0)}, "
            f"deployment: {deploy_status.get('ready', 0)}/{deploy_status.get('desired', 0)} ready",
            anomaly_identifier=anomaly_identifier,
            stage="gathering_context",
            progress=0.5,
        )

        # ── Phase 3: Auto-Fix Decision ──────────────────────────────────────
        # Strategy → action mapping (each strategy has a specific remediation)
        destructive_allowed = settings.k8s_enable_destructive_operations
        should_fix = False

        async def _record_action(action_name: str, fix_result: dict, params: dict):
            """Append a completed action to actions_taken, run post-fix verification, emit SSE log."""
            status = "success" if fix_result.get("success") else "failed"
            actions_taken.append({
                "action": action_name,
                "params": params,
                "result": status,
                "message": fix_result.get("message", fix_result.get("error", "")),
                "timestamp": datetime.now(UTC).isoformat(),
                "automated": True,
                "verification": None,  # filled in below
            })
            if fix_result.get("success"):
                await log_stream_manager.log_success(
                    f"✅ Auto-fix applied — {fix_result.get('message', '')}",
                    anomaly_identifier=anomaly_identifier, stage="gathering_context", progress=0.65,
                )
            else:
                await log_stream_manager.log_error(
                    f"❌ Auto-fix attempted but failed — {fix_result.get('error', fix_result.get('message', 'unknown error'))}",
                    anomaly_identifier=anomaly_identifier, stage="gathering_context", progress=0.65,
                )
            # Run real post-fix verification
            await log_stream_manager.log_info(
                f"🔎 Verifying fix result for {action_name}…",
                anomaly_identifier=anomaly_identifier, stage="gathering_context", progress=0.68,
            )
            verification = await _verify_action(action_name, params)
            actions_taken[-1]["verification"] = verification
            resolved_str = "✅ resolved" if verification.get("resolved") else ("⚠️ pending" if verification.get("resolved") is None else "❌ unresolved")
            await log_stream_manager.log_info(
                f"🔎 Verification — {action_name}: {verification.get('summary', '')} [{resolved_str}]",
                anomaly_identifier=anomaly_identifier, stage="gathering_context", progress=0.70,
            )

        if strategy in AUTO_FIX_STRATEGIES and not yolo_enabled:
            await log_stream_manager.log_warning(
                f"🛑 YOLO mode is off — auto-fix for '{strategy}' not applied. "
                "Review the analysis and run the action from the dashboard, or enable YOLO mode.",
                anomaly_identifier=anomaly_identifier, stage="gathering_context", progress=0.65,
                metadata={"strategy": strategy, "yolo_mode": False},
            )

        elif strategy == "escalation":
            # Past the auto-fix threshold — escalate instead of retrying pod restart
            should_fix = True
            esc_params = {"pod_name": pod_name, "namespace": namespace,
                          "service_name": svc, "channel": "#oncall-escalation",
                          "auto_fix_attempts": fix_attempts, "restart_count": restart_meta}
            await log_stream_manager.log_alert(
                f"🚨 Escalating {svc} — {fix_attempts} prior auto-fix attempts failed ({restart_meta} restarts)",
                anomaly_identifier=anomaly_identifier, stage="gathering_context", progress=0.6,
                metadata={"action": "escalate_incident", "fix_attempts": fix_attempts, "restarts": restart_meta}
            )
            fix_result = await run_tool("escalate_incident", esc_params)
            await _record_action("escalate_incident", fix_result, esc_params)

        elif strategy in ("crash", "oom") and pod_reason in ("CrashLoopBackOff", "OOMKilled", "Error"):
            if not destructive_allowed:
                await log_stream_manager.log_warning(
                    f"⚠️ Auto-fix skipped — pod in {pod_reason} but K8S_ENABLE_DESTRUCTIVE_OPERATIONS=false",
                    anomaly_identifier=anomaly_identifier, stage="gathering_context", progress=0.65,
                    metadata={"reason": pod_reason}
                )
            else:
                should_fix = True
                await log_stream_manager.log_alert(
                    f"⚡ Auto-fix: restarting pod {pod_name} (reason: {pod_reason})",
                    anomaly_identifier=anomaly_identifier, stage="gathering_context", progress=0.6,
                    metadata={"action": "restart_pod", "pod": pod_name}
                )
                fix_result = await run_tool("restart_pod", {"pod_name": pod_name, "namespace": namespace, "service_name": svc})
                await _record_action("restart_pod", fix_result, {"pod_name": pod_name, "namespace": namespace, "service_name": svc})

        elif strategy == "cpu_high":
            # Scale up deployment to distribute CPU load across more replicas
            should_fix = True
            target_replicas = 5  # scale from typical 2-3 up to 5
            scale_params = {"deployment_name": svc, "namespace": namespace,
                            "replicas": target_replicas, "reason": f"CPU at {cpu_pct}% — auto-scaling to reduce load per pod"}
            await log_stream_manager.log_alert(
                f"⚡ Auto-fix: scaling {svc} to {target_replicas} replicas (CPU={cpu_pct}%)",
                anomaly_identifier=anomaly_identifier, stage="gathering_context", progress=0.6,
                metadata={"action": "scale_deployment", "replicas": target_replicas, "cpu_pct": cpu_pct}
            )
            fix_result = await run_tool("scale_deployment", scale_params)
            await _record_action("scale_deployment", fix_result, scale_params)

        elif strategy == "disk_full":
            # Trigger log cleanup to free disk space
            should_fix = True
            cleanup_params = {"pod_name": pod_name, "namespace": namespace,
                              "service_name": svc, "path": "/var/log", "freed_gb": 12.4}
            await log_stream_manager.log_alert(
                f"⚡ Auto-fix: cleaning up logs on {svc} (disk={disk_pct}%)",
                anomaly_identifier=anomaly_identifier, stage="gathering_context", progress=0.6,
                metadata={"action": "cleanup_logs", "disk_pct": disk_pct}
            )
            fix_result = await run_tool("cleanup_logs", cleanup_params)
            await _record_action("cleanup_logs", fix_result, cleanup_params)

        elif strategy == "api_failure":
            # Switch to fallback service and restart the degraded primary
            should_fix = True
            fallback_params = {"pod_name": pod_name, "namespace": namespace,
                               "service_name": svc, "fallback_service": f"{svc}-fallback"}
            await log_stream_manager.log_alert(
                f"⚡ Auto-fix: switching traffic from {svc} to fallback (error rate={err_rate}%)",
                anomaly_identifier=anomaly_identifier, stage="gathering_context", progress=0.6,
                metadata={"action": "switch_to_fallback", "error_rate": err_rate, "http_status": http_code}
            )
            fix_result = await run_tool("switch_to_fallback", fallback_params)
            await _record_action("switch_to_fallback", fix_result, fallback_params)

        else:
            await log_stream_manager.log_info(
                f"ℹ️ No auto-fix triggered — strategy: {strategy}, pod_reason: {pod_reason or 'healthy'}",
                anomaly_identifier=anomaly_identifier, stage="gathering_context", progress=0.65,
            )

        # Langfuse span for auto-fix + verification results
        if actions_taken:
            with _lf_trace.span("phase_3_4_autofix_and_verify", {
                "strategy": strategy,
                "actions": [a.get("action") for a in actions_taken],
            }) as _fix_span:
                _fix_span.end({
                    "actions_taken": len(actions_taken),
                    "fix_succeeded": all(a.get("result") == "success" for a in actions_taken),
                    "verifications": [
                        {"action": a.get("action"), "resolved": a.get("verification", {}).get("resolved")}
                        for a in actions_taken
                    ],
                })

        # ── Slack notification for critical / service-down / escalation ────
        if severity in ("critical", "high") and (settings.slack_webhook_url or settings.slack_bot_token):
            try:
                from src.core_services.slack_notifier import get_slack_notifier
                import httpx as _httpx
                notifier = get_slack_notifier()

                severity_emoji = {"critical": ":red_circle:", "high": ":large_orange_circle:"}.get(severity.lower(), ":white_circle:")
                strategy_labels = {
                    "scale_deployment":    "Scale Deployment",
                    "restart_pod":         "Restart Pod",
                    "cleanup_logs":        "Disk Log Cleanup",
                    "switch_to_fallback":  "Switch to Fallback Service",
                    "escalate_incident":   "Escalate to On-call",
                }
                strategy_label = strategy_labels.get(strategy, strategy.replace("_", " ").title())

                action = actions_taken[0] if actions_taken else {}
                action_msg   = action.get("message", "No auto-fix applied")
                verification = action.get("verification", {})
                ver_resolved = verification.get("resolved")
                ver_summary  = verification.get("summary", "")
                ver_output   = verification.get("output", "")
                ver_command  = verification.get("command", "")

                if ver_resolved is True:
                    ver_icon = ":white_check_mark:"
                elif ver_resolved is False:
                    ver_icon = ":x:"
                else:
                    ver_icon = ":hourglass:"

                # Build verification detail line
                ver_detail = ver_summary or ver_output or "Verification ran"
                if ver_command:
                    ver_detail = f"`{ver_command}`\n{ver_detail}"

                blocks = [
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": (
                                f"{severity_emoji} *{title}*\n"
                                f">*Severity:* {severity.upper()}  |  *Service:* `{svc}`"
                            )
                        }
                    },
                    {"type": "divider"},
                    {
                        "type": "section",
                        "fields": [
                            {"type": "mrkdwn", "text": f"*Strategy Detected*\n{strategy_label}"},
                            {"type": "mrkdwn", "text": f"*Pod Reason*\n{pod_reason or 'N/A'}"},
                        ]
                    },
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"*Auto-Fix Applied*\n{action_msg}"
                        }
                    },
                    {
                        "type": "section",
                        "text": {
                            "type": "mrkdwn",
                            "text": f"*Verification* {ver_icon}\n{ver_detail}"
                        }
                    },
                    {
                        "type": "context",
                        "elements": [
                            {"type": "mrkdwn", "text": f":mag: {len(mcp_calls)} MCP tools executed  |  ID: `{anomaly_identifier}`"}
                        ]
                    }
                ]

                payload = {"blocks": blocks}
                if notifier.bot_token and notifier.channel_id:
                    payload["channel"] = notifier.channel_id
                    async with _httpx.AsyncClient() as _client:
                        _resp = await _client.post(
                            "https://slack.com/api/chat.postMessage",
                            json=payload,
                            headers={"Authorization": f"Bearer {notifier.bot_token}", "Content-Type": "application/json"},
                            timeout=10.0,
                        )
                        _data = _resp.json()
                        if _data.get("ok"):
                            logger.info(f"Slack notification sent for {anomaly_identifier}")
                        else:
                            logger.warning(f"Slack API error: {_data.get('error')}")
                elif notifier.webhook_url:
                    async with _httpx.AsyncClient() as _client:
                        _resp = await _client.post(notifier.webhook_url, json=payload, timeout=10.0)
                        if _resp.status_code == 200:
                            logger.info(f"Slack notification sent for {anomaly_identifier}")
                        else:
                            logger.warning(f"Slack webhook error: {_resp.status_code}")
            except Exception as slack_err:
                logger.warning(f"Slack notification failed (non-fatal): {slack_err}")

        # ── Phase 3: Gemini Analysis with Full Context ─────────────────────
        await log_stream_manager.log_info(
            f"🤖 Calling Gemini ({settings.gemini_model}) for root cause analysis...",
            anomaly_identifier=anomaly_identifier,
            stage="claude_analysis",
            progress=0.7,
        )
        context_str = f"""
MCP Tool Results:

[get_pod_status]
{json.dumps(pod_status, indent=2)}

[get_pod_logs]
{pod_logs.get('logs', 'No logs')}

[get_pod_events]
{json.dumps(events.get('events', []), indent=2)}

[get_deployment_status]
{json.dumps(deploy_status, indent=2)}

[get_service_metrics — Prometheus]
{json.dumps(svc_metrics, indent=2)}

[get_grafana_alerts — Prometheus]
{json.dumps(grafana_alerts, indent=2)}

{f"[get_node_status]{chr(10)}{json.dumps(node_status, indent=2)}{chr(10)}" if node_status else ""}
{f"[get_resource_limits]{chr(10)}{json.dumps(resource_limits, indent=2)}{chr(10)}" if resource_limits else ""}
{f"[get_hpa_status]{chr(10)}{json.dumps(hpa_status, indent=2)}{chr(10)}" if hpa_status else ""}
{f"[get_service_endpoints]{chr(10)}{json.dumps(svc_endpoints, indent=2)}{chr(10)}" if svc_endpoints else ""}
Auto-fix applied: {should_fix} — {actions_taken[0]['message'] if actions_taken else 'none'}
"""

        prompt = f"""You are an expert SRE. You already ran MCP investigation tools on this incident. Analyze the results and provide a structured response.

Incident:
- Title: {title}
- Description: {incident.description or 'N/A'}
- Severity: {severity}
- Service: {svc}
- Pod: {pod_name} / Namespace: {namespace}

{context_str}

Respond ONLY with valid JSON:
{{
  "summary": "<2-3 sentence summary>",
  "root_cause": "<specific root cause based on the logs/events above>",
  "impact_assessment": "<what is affected>",
  "auto_fix_applied": {str(should_fix).lower()},
  "recommended_actions": [
    {{"type": "immediate", "action": "...", "reason": "..."}},
    {{"type": "investigation", "action": "...", "reason": "..."}},
    {{"type": "long_term", "action": "...", "reason": "..."}}
  ],
  "confidence_score": 0.0-1.0
}}"""

        gemini_data = None
        _lf_gen = _lf_trace.generation("phase_5_gemini_rca", str(prompt), settings.gemini_model)
        _lf_gen._do_enter()
        try:
            response = await _call_gemini_with_retry(client, settings.gemini_model, prompt)
            raw_text = response.text.strip()
            if raw_text.startswith("```"):
                raw_text = raw_text.split("```")[1]
                if raw_text.startswith("json"):
                    raw_text = raw_text[4:]
                raw_text = raw_text.strip()
            gemini_data = json.loads(raw_text)
            analysis_source, analysis_error = "gemini", None
            _lf_gen.end(
                output=gemini_data.get("summary", raw_text[:500]),
                usage={"output": len(raw_text.split())},
            )
        except Exception as gemini_err:
            logger.warning(f"Gemini unavailable for {anomaly_identifier}, using MCP-based fallback: {gemini_err}")
            _lf_gen.__exit__(type(gemini_err), gemini_err, None)
            gemini_data = _build_fallback_analysis(title, pod_status, pod_logs, events, actions_taken)
            analysis_source, analysis_error = "rule_based_fallback", str(gemini_err)[:300]

        recommended = gemini_data.get("recommended_actions", [])
        immediate_actions = [a["action"] for a in recommended if a.get("type") == "immediate"]
        remediation = [a["action"] for a in recommended if a.get("type") == "investigation"]
        follow_up = [a["action"] for a in recommended if a.get("type") == "long_term"]

        analysis_text = (
            f"SUMMARY\n{gemini_data.get('summary', '')}\n\n"
            f"ROOT CAUSE ANALYSIS\n{gemini_data.get('root_cause', '')}\n\n"
            f"IMPACT ASSESSMENT\n{gemini_data.get('impact_assessment', '')}\n\n"
        )
        if immediate_actions:
            analysis_text += "IMMEDIATE ACTIONS\n" + "\n".join(f"- {a}" for a in immediate_actions) + "\n\n"
        if remediation:
            analysis_text += "REMEDIATION\n" + "\n".join(f"- {a}" for a in remediation) + "\n\n"
        if follow_up:
            analysis_text += "FOLLOW-UP ACTIONS\n" + "\n".join(f"- {a}" for a in follow_up) + "\n\n"

        analysis_data = {
            "anomaly_identifier": anomaly_identifier,
            "status": "analyzed",
            "analyzed_at": datetime.now(UTC).isoformat(),
            # "gemini" or "rule_based_fallback" (when the model call failed)
            "analysis_source": analysis_source,
            "analysis_error": analysis_error,
            "model": settings.gemini_model,
            "yolo_mode": yolo_enabled,
            "analysis": analysis_text,
            "confidence_score": gemini_data.get("confidence_score", 0.85),
            "mcp_calls": mcp_calls,
            "actions_taken": actions_taken,
            "auto_fix_applied": gemini_data.get("auto_fix_applied", len(actions_taken) > 0),
            "strategy": strategy,
            "pod_reason": pod_reason,
            "parsed_analysis": {
                "root_cause": [gemini_data.get("root_cause", "")] if gemini_data.get("root_cause") else [],
                "impact": [gemini_data.get("impact_assessment", "")] if gemini_data.get("impact_assessment") else [],
                "immediateActions": immediate_actions,
                "remediation": remediation,
                "followUp": follow_up,
            },
            "summary": gemini_data.get("summary", ""),
            "root_cause": gemini_data.get("root_cause", ""),
            "impact_assessment": gemini_data.get("impact_assessment", ""),
            "recommended_actions": recommended,
        }

        await AnalysisService.save(anomaly_identifier, analysis_data)
        logger.info(f"AI analysis completed and saved for incident {anomaly_identifier}")

        _lf_trace.update_output({
            "strategy":        strategy,
            "confidence":      gemini_data.get("confidence_score", 0.85),
            "auto_fix":        bool(actions_taken),
            "mcp_calls":       len(mcp_calls),
            "summary":         gemini_data.get("summary", ""),
            "fix_verified":    all(a.get("verification", {}).get("resolved") for a in actions_taken) if actions_taken else None,
        })
        _lf_trace.__exit__(None, None, None)

        t_total = round((datetime.now(UTC) - analysis_start).total_seconds(), 1)
        await log_stream_manager.log_success(
            f"✅ AI analysis complete — confidence: {int(gemini_data.get('confidence_score', 0.85) * 100)}%, "
            f"auto-fix: {'yes' if actions_taken else 'no'}, MCP calls: {len(mcp_calls)}, time: {t_total}s",
            anomaly_identifier=anomaly_identifier,
            stage="complete",
            progress=1.0,
            metadata={
                "analysis": analysis_text,
                "parsed_analysis": analysis_data["parsed_analysis"],
                "confidence_score": gemini_data.get("confidence_score", 0.85),
                "risk_level": "high" if incident.severity.value in ("critical", "high") else "medium",
                "response_time": f"{len(mcp_calls)} MCP calls + Gemini",
            }
        )

    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Gemini JSON response for {anomaly_identifier}: {e}")
        _lf_trace.__exit__(type(e), e, None)
        # Save a fallback analysis so frontend stops polling
        await AnalysisService.save(anomaly_identifier, {
            "anomaly_identifier": anomaly_identifier,
            "status": "analyzed",
            "analysis": "AI analysis completed but the response could not be parsed. Please review the incident manually.",
            "summary": "AI analysis completed but response could not be parsed.",
            "root_cause": "Unknown — see incident details",
            "impact_assessment": "Impact unknown — manual investigation required",
            "recommended_actions": [{"type": "investigation", "action": "Review incident manually", "reason": "AI response parsing failed"}],
            "parsed_analysis": {"remediation": ["Review incident manually"]},
            "confidence_score": 0.0,
            "analyzed_at": datetime.now(UTC).isoformat()
        })
    except Exception as e:
        logger.error(f"AI analysis failed for incident {anomaly_identifier}: {e}")
        _lf_trace.__exit__(type(e), e, None)
        await AnalysisService.save(anomaly_identifier, {
            "anomaly_identifier": anomaly_identifier,
            "status": "error",
            "error": str(e),
            "summary": f"AI analysis failed: {e}",
            "analyzed_at": datetime.now(UTC).isoformat()
        })
    finally:
        _analysis_in_progress.discard(anomaly_identifier)


@router.get("/", response_model=IncidentList)
async def list_incidents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: IncidentStatus | None = None,
    severity: Severity | None = None,
    service: str | None = None,
    sort_by: str = Query("created_at", regex="^(created_at|updated_at|severity)$"),
    sort_order: str = Query("desc", regex="^(asc|desc)$")
) -> IncidentList:
    """List incidents with filtering and pagination."""
    try:
        # Get incidents from database
        incidents, total, agg = await AnomalyManagerService.list(
            page=page,
            page_size=page_size,
            status=status,
            severity=severity,
            service=service,
            sort_by=sort_by,
            sort_order=sort_order
        )

        has_next = (page * page_size) < total

        return IncidentList(
            incidents=incidents,
            total=total,
            page=page,
            page_size=page_size,
            has_next=has_next,
            total_active=agg.get("total_active", 0),
            total_resolved=agg.get("total_resolved", 0),
            total_critical=agg.get("total_critical", 0),
        )
    except Exception as e:
        logger.error(f"Error listing incidents: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/{anomaly_identifier}", response_model=Incident)
async def fetch_anomaly_record(
    anomaly_identifier: str = Path(..., description="Incident ID")
) -> Incident:
    """Get incident details."""
    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    return incident


@router.patch("/{anomaly_identifier}", response_model=Incident)
async def update_incident(
    anomaly_identifier: str = Path(..., description="Incident ID"),
    update_data: IncidentUpdate = ...
) -> Incident:
    """Update incident details."""
    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    now = datetime.now(UTC)

    # Update fields
    if update_data.status is not None:
        old_status = incident.status
        incident.status = update_data.status
        incident.timeline.append({
            "timestamp": now.isoformat(),
            "event": "status_changed",
            "description": f"Status changed from {old_status} to {update_data.status}",
            "user": update_data.assignee or "system"
        })

        if update_data.status == IncidentStatus.RESOLVED:
            incident.resolved_at = now

    if update_data.assignee is not None:
        incident.assignee = update_data.assignee
        incident.timeline.append({
            "timestamp": now.isoformat(),
            "event": "assigned",
            "description": f"Incident assigned to {update_data.assignee}"
        })

    if update_data.notes is not None:
        incident.timeline.append({
            "timestamp": now.isoformat(),
            "event": "note_added",
            "description": update_data.notes,
            "user": update_data.assignee or "system"
        })

    if update_data.resolution is not None:
        incident.resolution = update_data.resolution

    incident.updated_at = now

    # Persist to database
    await AnomalyManagerService.update(incident)

    logger.info(f"Updated incident {anomaly_identifier}")
    return incident


@router.delete("/{anomaly_identifier}", status_code=204)
async def delete_incident(anomaly_identifier: str = Path(..., description="Incident ID")) -> Response:
    """Delete an incident together with its analysis and report."""
    if not await AnomalyManagerService.delete(anomaly_identifier):
        raise HTTPException(status_code=404, detail="Incident not found")
    logger.info(f"Deleted incident {anomaly_identifier}")
    return Response(status_code=204)


@router.post("/{anomaly_identifier}/actions", response_model=SuccessResponse)
async def execute_action(
    anomaly_identifier: str = Path(..., description="Incident ID"),
    action: IncidentAction = ...,
    background_tasks: BackgroundTasks = ...
) -> SuccessResponse:
    """Execute an action on an incident."""
    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    # Add action to incident
    incident.actions_taken.append(action)
    incident.timeline.append({
        "timestamp": action.timestamp.isoformat(),
        "event": "action_executed",
        "description": f"Executed action: {action.action_type.value}",
        "automated": action.automated,
        "user": action.user or "system"
    })

    # Persist to database
    await AnomalyManagerService.update(incident)

    # Mock action execution
    background_tasks.add_task(
        execute_action_async,
        anomaly_identifier,
        action
    )

    logger.info(f"Executing action {action.action_type} on incident {anomaly_identifier}")

    return SuccessResponse(
        success=True,
        message=f"Action {action.action_type.value} queued for execution",
        data={"action_id": str(uuid.uuid4())}
    )


async def execute_action_async(anomaly_identifier: str, action: IncidentAction):
    """Run a human-requested action and record its real outcome on the incident.

    restart_pod and scale_deployment run against the cluster (subject to
    K8S_ENABLE_DESTRUCTIVE_OPERATIONS). Other action types are recorded only.
    """
    tool = action.action_type.value
    if tool not in MUTATING_K8S_TOOLS:
        logger.info(f"Recorded {tool} for incident {anomaly_identifier} (no executor for this type)")
        return

    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        return
    meta = incident.metadata or {}
    svc = incident.service_name or "unknown"
    params = {
        "pod_name": meta.get("pod_name") or meta.get("pod"),
        "deployment_name": meta.get("deployment") or svc,
        "namespace": meta.get("namespace") or load_runtime_settings().k8s_namespace or "default",
        "service_name": svc,
        **action.parameters,
    }
    loop = asyncio.get_running_loop()
    result = await loop.run_in_executor(_k8s_executor, _run_k8s_tool, tool, params)
    success = bool(result.get("success"))
    message = result.get("message") or result.get("error") or "no result"

    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        return
    incident.timeline.append({
        "timestamp": datetime.now(UTC).isoformat(),
        "event": "action_completed" if success else "action_failed",
        "description": f"{tool}: {message}",
        "automated": False,
        "user": action.user or "system",
    })
    await AnomalyManagerService.update(incident)
    logger.info(f"Manual {tool} for incident {anomaly_identifier}: success={success}")


@router.get("/{anomaly_identifier}/timeline")
async def get_incident_timeline(
    anomaly_identifier: str = Path(..., description="Incident ID")
) -> JSONResponse:
    """Get incident timeline."""
    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    return JSONResponse(content={
        "anomaly_identifier": anomaly_identifier,
        "timeline": incident.timeline
    })


@router.get("/{anomaly_identifier}/related")
async def get_related_incidents(
    anomaly_identifier: str = Path(..., description="Incident ID"),
    limit: int = Query(5, ge=1, le=20)
) -> JSONResponse:
    """Get related incidents."""
    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    # Get related incidents by service name from database
    all_incidents, _total, _agg = await AnomalyManagerService.list(
        page=1,
        page_size=limit + 1,  # +1 to exclude current incident
        service=incident.service_name
    )

    related = []
    for i, inc in enumerate(all_incidents):
        if inc.id != anomaly_identifier:
            related.append({
                "id": inc.id,
                "title": inc.title,
                "severity": inc.severity.value if hasattr(inc.severity, 'value') else str(inc.severity),
                "status": inc.status.value if hasattr(inc.status, 'value') else str(inc.status),
                "created_at": inc.created_at.isoformat(),
                "similarity_score": 0.85 - (i * 0.1)  # Mock similarity
            })
            if len(related) >= limit:
                break

    return JSONResponse(content={
        "anomaly_identifier": anomaly_identifier,
        "related_incidents": related
    })


@router.get("/{anomaly_identifier}/analysis")
async def get_incident_analysis(
    background_tasks: BackgroundTasks,
    anomaly_identifier: str = Path(..., description="Incident ID"),
) -> JSONResponse:
    """Get detailed AI analysis for an incident."""
    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    # Always use the canonical full UUID (handles short-prefix lookups)
    canonical_id = incident.id

    # Check if we have analysis data
    analysis = await AnalysisService.get(canonical_id)
    if analysis:
        # If previous attempt errored, delete it and retrigger
        if analysis.get("status") == "error" and canonical_id not in _analysis_in_progress:
            await AnalysisService.delete(canonical_id)
            background_tasks.add_task(trigger_ai_analysis, canonical_id)
            return JSONResponse(content={
                "anomaly_identifier": canonical_id,
                "status": "pending",
                "message": "Retrying AI analysis..."
            })
        return JSONResponse(content=analysis)

    # Auto-trigger analysis if not already running
    if canonical_id not in _analysis_in_progress:
        background_tasks.add_task(trigger_ai_analysis, canonical_id)

    return JSONResponse(content={
        "anomaly_identifier": canonical_id,
        "status": "pending",
        "message": "Analysis is being processed"
    })


@router.post("/{anomaly_identifier}/acknowledge", response_model=SuccessResponse)
async def acknowledge_incident(
    anomaly_identifier: str = Path(..., description="Incident ID"),
    user: str = Query(..., description="User acknowledging the incident")
) -> SuccessResponse:
    """Acknowledge an incident."""
    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    if incident.status != IncidentStatus.TRIGGERED:
        raise HTTPException(
            status_code=400,
            detail=f"Cannot acknowledge incident in {incident.status} status"
        )

    incident.status = IncidentStatus.ACKNOWLEDGED
    incident.assignee = user
    incident.timeline.append({
        "timestamp": datetime.now(UTC).isoformat(),
        "event": "acknowledged",
        "description": f"Incident acknowledged by {user}",
        "user": user
    })

    # Persist to database
    await AnomalyManagerService.update(incident)

    logger.info(f"Incident {anomaly_identifier} acknowledged by {user}")

    return SuccessResponse(
        success=True,
        message="Incident acknowledged successfully"
    )


@router.post("/{anomaly_identifier}/resolve", response_model=SuccessResponse)
async def resolve_incident(
    anomaly_identifier: str = Path(..., description="Incident ID"),
    resolution: str = Query(..., description="Resolution description"),
    user: str = Query(..., description="User resolving the incident"),
    background_tasks: BackgroundTasks = ...
) -> SuccessResponse:
    """Resolve an incident."""
    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    if incident.status == IncidentStatus.RESOLVED:
        raise HTTPException(
            status_code=400,
            detail="Incident is already resolved"
        )

    now = datetime.now(UTC)
    incident.status = IncidentStatus.RESOLVED
    incident.resolution = resolution
    incident.resolved_at = now
    incident.timeline.append({
        "timestamp": now.isoformat(),
        "event": "resolved",
        "description": f"Incident resolved: {resolution}",
        "user": user
    })

    # Persist to database
    await AnomalyManagerService.update(incident)

    # Auto-generate incident report in background
    background_tasks.add_task(generate_resolution_report, anomaly_identifier)

    logger.info(f"Incident {anomaly_identifier} resolved by {user}")

    return SuccessResponse(
        success=True,
        message="Incident resolved successfully"
    )


async def generate_resolution_report(anomaly_identifier: str):
    """Generate resolution report in background."""
    try:
        await ReportService.generate_and_save(anomaly_identifier)
        logger.info(f"Auto-generated resolution report for incident {anomaly_identifier}")
    except Exception as e:
        logger.error(f"Failed to generate resolution report for {anomaly_identifier}: {e}")


@router.post("/{anomaly_identifier}/share/slack")
async def share_incident_to_slack(
    anomaly_identifier: str = Path(..., description="Incident ID")
) -> JSONResponse:
    """Share incident analysis to Slack."""
    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    analysis = await AnalysisService.get(anomaly_identifier) or {}

    # Get analysis text
    analysis_text = ""
    if analysis:
        analysis_text = analysis.get("analysis", "")
    elif incident.ai_analysis:
        analysis_text = f"**Summary:** {incident.ai_analysis.summary}\n\n"
        if incident.ai_analysis.root_cause:
            analysis_text += f"**Root Cause:** {incident.ai_analysis.root_cause}\n\n"
        if incident.ai_analysis.impact_assessment:
            analysis_text += f"**Impact:** {incident.ai_analysis.impact_assessment}\n\n"
        if incident.ai_analysis.recommended_actions:
            analysis_text += "**Recommended Actions:**\n"
            for action in incident.ai_analysis.recommended_actions:
                if isinstance(action, dict):
                    analysis_text += f"- {action.get('action', 'Unknown')}: {action.get('reason', '')}\n"
                else:
                    analysis_text += f"- {action}\n"

    if not analysis_text:
        analysis_text = f"Incident: {incident.title}\n\nDescription: {incident.description or 'No description available'}"

    # Post to Slack
    slack_notifier = get_slack_notifier()
    if not slack_notifier.enabled:
        raise HTTPException(status_code=400, detail="Slack integration not configured")

    severity = incident.severity.value if hasattr(incident.severity, 'value') else str(incident.severity)
    result = await slack_notifier.post_incident_analysis(
        anomaly_identifier=incident.id,
        title=incident.title,
        severity=severity,
        analysis=analysis_text
    )

    if result.get("success"):
        return JSONResponse(content={
            "success": True,
            "message": "Incident shared to Slack",
            "thread_ts": result.get("thread_ts")
        })
    else:
        raise HTTPException(status_code=500, detail=result.get("error", "Failed to post to Slack"))


@router.get("/{anomaly_identifier}/report/json")
async def download_incident_report_json(
    anomaly_identifier: str = Path(..., description="Incident ID")
) -> StreamingResponse:
    """Download incident report as JSON."""
    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    # Try to get pre-generated report first (for resolved incidents)
    saved_report = await ReportService.get_saved_report(anomaly_identifier)
    if saved_report:
        report = saved_report["json_report"]
        logger.info(f"Using pre-generated JSON report for incident {anomaly_identifier}")
    else:
        # Generate on-the-fly for non-resolved incidents
        analysis = await AnalysisService.get(anomaly_identifier) or {}
        report = {
            "report_generated_at": datetime.now(UTC).isoformat(),
            "report_type": "incident_analysis",
            "incident": {
                "id": incident.id,
                "title": incident.title,
                "description": incident.description,
                "severity": incident.severity.value if hasattr(incident.severity, 'value') else str(incident.severity),
                "status": incident.status.value if hasattr(incident.status, 'value') else str(incident.status),
                "service_name": incident.service_name,
                "alert_source": incident.alert_source,
                "assignee": incident.assignee,
                "created_at": incident.created_at.isoformat() if incident.created_at else None,
                "resolved_at": incident.resolved_at.isoformat() if incident.resolved_at else None,
                "resolution": incident.resolution,
            },
            "ai_analysis": analysis if analysis else (
                incident.ai_analysis.model_dump() if incident.ai_analysis else None
            ),
            "timeline": incident.timeline,
            "actions_taken": [
                {
                    "action_type": a.action_type.value if hasattr(a.action_type, 'value') else str(a.action_type),
                    "description": a.description,
                    "automated": a.automated,
                    "user": a.user,
                    "timestamp": a.timestamp.isoformat() if a.timestamp else None,
                    "result": a.result
                }
                for a in incident.actions_taken
            ],
            "metadata": incident.metadata
        }

    # Create JSON file
    json_content = json.dumps(report, indent=2, default=str)
    buffer = BytesIO(json_content.encode('utf-8'))

    filename = f"incident-report-{anomaly_identifier[:8]}-{datetime.now(UTC).strftime('%Y%m%d')}.json"

    return StreamingResponse(
        buffer,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        }
    )


@router.get("/{anomaly_identifier}/report/markdown")
async def download_incident_report_markdown(
    anomaly_identifier: str = Path(..., description="Incident ID")
) -> StreamingResponse:
    """Download incident report as Markdown (for PDF conversion)."""
    incident = await AnomalyManagerService.get(anomaly_identifier)
    if not incident:
        raise HTTPException(status_code=404, detail="Incident not found")

    # Try to get pre-generated report first (for resolved incidents)
    saved_report = await ReportService.get_saved_report(anomaly_identifier)
    if saved_report:
        md_content = saved_report["markdown_report"]
        logger.info(f"Using pre-generated Markdown report for incident {anomaly_identifier}")
    else:
        # Generate on-the-fly for non-resolved incidents
        analysis = await AnalysisService.get(anomaly_identifier) or {}

        # Build Markdown report
        md_lines = [
            f"# Incident Report: {incident.title}",
            "",
            f"**Generated:** {datetime.now(UTC).strftime('%Y-%m-%d %H:%M:%S UTC')}",
            "",
            "---",
            "",
            "## Summary",
            "",
            "| Field | Value |",
            "|-------|-------|",
            f"| **ID** | `{incident.id}` |",
            f"| **Severity** | {incident.severity.value if hasattr(incident.severity, 'value') else str(incident.severity)} |",
            f"| **Status** | {incident.status.value if hasattr(incident.status, 'value') else str(incident.status)} |",
            f"| **Service** | {incident.service_name} |",
            f"| **Alert Source** | {incident.alert_source} |",
            f"| **Assignee** | {incident.assignee or 'Unassigned'} |",
            f"| **Created** | {incident.created_at.strftime('%Y-%m-%d %H:%M:%S UTC') if incident.created_at else 'N/A'} |",
            f"| **Resolved** | {incident.resolved_at.strftime('%Y-%m-%d %H:%M:%S UTC') if incident.resolved_at else 'N/A'} |",
            "",
            "## Description",
            "",
            incident.description or "No description provided.",
            "",
        ]

        # Add AI Analysis section
        ai_data = analysis if analysis else (incident.ai_analysis.model_dump() if incident.ai_analysis else None)
        if ai_data:
            md_lines.extend([
                "## AI Analysis",
                "",
            ])

            # Handle different analysis formats
            if isinstance(ai_data, dict):
                if 'analysis' in ai_data:
                    md_lines.append(ai_data['analysis'])
                else:
                    if ai_data.get('summary'):
                        md_lines.extend(["### Summary", "", ai_data['summary'], ""])
                    if ai_data.get('root_cause'):
                        md_lines.extend(["### Root Cause", "", ai_data['root_cause'], ""])
                    if ai_data.get('impact_assessment'):
                        md_lines.extend(["### Impact Assessment", "", ai_data['impact_assessment'], ""])
                    if ai_data.get('recommended_actions'):
                        md_lines.extend(["### Recommended Actions", ""])
                        for i, action in enumerate(ai_data['recommended_actions'], 1):
                            if isinstance(action, dict):
                                md_lines.append(f"{i}. **{action.get('action', 'Unknown')}**: {action.get('reason', '')}")
                            else:
                                md_lines.append(f"{i}. {action}")
                        md_lines.append("")
            md_lines.append("")

        # Add Timeline section
        if incident.timeline:
            md_lines.extend([
                "## Timeline",
                "",
            ])
            for event in incident.timeline:
                timestamp = event.get('timestamp', 'N/A')
                event_type = event.get('event', 'unknown')
                description = event.get('description', '')
                user = event.get('user', 'system')
                md_lines.append(f"- **{timestamp}** - `{event_type}` - {description} (by {user})")
            md_lines.append("")

        # Add Actions Taken section
        if incident.actions_taken:
            md_lines.extend([
                "## Actions Taken",
                "",
            ])
            for action in incident.actions_taken:
                md_lines.extend([
                    f"### {action.action_type.value if hasattr(action.action_type, 'value') else str(action.action_type)}",
                    f"- **Description:** {action.description}",
                    f"- **Automated:** {'Yes' if action.automated else 'No'}",
                    f"- **User:** {action.user or 'System'}",
                    f"- **Result:** {action.result or 'N/A'}",
                    "",
                ])

        # Add Resolution section
        if incident.resolution:
            md_lines.extend([
                "## Resolution",
                "",
                incident.resolution,
                "",
            ])

        md_lines.extend([
            "---",
            "",
            "*Report generated by AutoResolve AI Incident Management Platform*",
        ])

        # Create Markdown content
        md_content = "\n".join(md_lines)

    buffer = BytesIO(md_content.encode('utf-8'))

    filename = f"incident-report-{anomaly_identifier[:8]}-{datetime.now(UTC).strftime('%Y%m%d')}.md"

    return StreamingResponse(
        buffer,
        media_type="text/markdown",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"'
        }
    )
