from typing import Any


async def _gather_k8s_context(self, alert: PagerAlert, alert_type: str) -> dict[str, Any]:
    """Gather Kubernetes-specific context based on alert type."""
    k8s = mcp_integrations.get("kubernetes")
    if not k8s:
        return {}

    context = {"alert_type": alert_type}
    metadata = alert.metadata
    namespace = metadata.get("namespace", "default")

    try:
        if alert_type == "pod_crash":
            pod_name = metadata.get("pod_name")
            if pod_name:
                # Get pod logs
                logs = await k8s.get_pod_logs(pod_name, namespace, tail_lines=100)
                context["pod_logs"] = logs

                # Get pod events
                events = await k8s.get_pod_events(pod_name, namespace)
                context["pod_events"] = events

                # Get pod description
                description = await k8s.describe_pod(pod_name, namespace)
                context["pod_description"] = description
                logs_result = await k8s.get_pod_logs(pod_name, namespace, tail_lines=100)
                if logs_result.get("success"):
                    context["pod_logs"] = logs_result.get("logs", "")

                # Get pod events
                events_result = await k8s.get_pod_events(pod_name, namespace)
                if events_result.get("success"):
                    context["pod_events"] = events_result.get("events", [])

                # Get pod description
                desc_result = await k8s.describe_pod(pod_name, namespace)
                if desc_result.get("success"):
                    context["pod_description"] = desc_result.get("description", "")

                # Suggest automated actions
                context["automated_actions"] = [
                    {
                        "action": "restart_pod",
                        "confidence": 0.7,
                        "params": {"pod_name": pod_name, "namespace": namespace},
                        "reason": "Pod is in CrashLoopBackOff, restart may resolve transient issues"
                    }
                ]
            else:
                # List all problematic pods
                pods = await k8s.list_pods(namespace)
                context["problematic_pods"] = [
                    p for p in pods.get("pods", [])
                    if p.get("status") in ["CrashLoopBackOff", "Error"]
                ]

        elif alert_type == "image_pull":
            pod_name = metadata.get("pod_name")
            if pod_name:
                events = await k8s.get_pod_events(pod_name, namespace)
                context["pod_events"] = events
                context["recommendation"] = "Check image name, registry credentials, and network connectivity"

        elif alert_type in ["high_memory", "high_cpu"]:
            # Get resource usage
            deployment_name = metadata.get("deployment_name")
            if deployment_name:
                deployment_status = await k8s.get_deployment_status(deployment_name, namespace)
                context["deployment_status"] = deployment_status

                # Suggest scaling
                current_replicas = deployment_status.get("deployment", {}).get("replicas", {}).get("desired", 1)
                context["automated_actions"] = [
                    {
                        "action": "scale_deployment",
                        "confidence": 0.6,
                        "params": {
                            "deployment_name": deployment_name,
                            "namespace": namespace,
                            "replicas": current_replicas + 1
                        },
                        "reason": f"High {alert_type.split('_')[1]} usage, scaling up may help"
                    }
                ]

        elif alert_type == "oom_kill":
            # For OOMKill alerts, find pods with high restart counts
            logger.info("Detecting OOMKill - searching for problematic pods...")
            pods_result = await k8s.list_pods(namespace)
            if pods_result.get("success", False) and "pods" in pods_result:
                all_pods = pods_result["pods"]
            else:
                # Fallback to fetch_context if list_pods doesn't work
                ctx_result = await k8s.fetch_context("list_pods", namespace=namespace)
                all_pods = ctx_result.get("pods", [])

            context["total_pods"] = len(all_pods)

            # Find pods with restarts or issues
            problematic_pods = []
            for pod in all_pods:
                if isinstance(pod, dict):
                    # Check for restart count or problematic status
                    if (pod.get("status") in ["CrashLoopBackOff", "Error", "OOMKilled"] or
                        pod.get("restarts", 0) > 0):
                        problematic_pods.append(pod)

            context["problematic_pods"] = problematic_pods

            # Generate automated actions for OOMKill
            automated_actions = []

            # Action 1: Check top memory consumers
            automated_actions.append({
                "action": "execute_kubectl_command",
                "confidence": 0.9,
                "params": {
                    "command": ["top", "pods", "--all-namespaces", "--sort-by=memory"],
                    "dry_run": False,
                    "auto_approve": True
                },
                "reason": "Identify memory-hungry pods to find OOMKill culprits"
            })

            # Action 2: Get events related to OOMKill
            automated_actions.append({
                "action": "execute_kubectl_command",
                "confidence": 0.85,
                "params": {
                    "command": ["get", "events", "--all-namespaces", "--field-selector", "reason=OOMKilling", "--sort-by=.lastTimestamp"],
                    "dry_run": False,
                    "auto_approve": True
                },
                "reason": "Check recent OOMKill events to identify affected pods"
            })

            # Action 3: If we found problematic pods, restart the worst one
            if problematic_pods:
                worst_pod = max(problematic_pods, key=lambda p: p.get("restarts", 0))
                automated_actions.append({
                    "action": "restart_pod",
                    "confidence": 0.7,
                    "params": {
                        "pod_name": worst_pod["name"],
                        "namespace": worst_pod.get("namespace", namespace)
                    },
                    "reason": f"Restart pod with {worst_pod.get('restarts', 0)} restarts to clear memory state"
                })

            # Action 4: Check node memory pressure
            automated_actions.append({
                "action": "execute_kubectl_command",
                "confidence": 0.8,
                "params": {
                    "command": ["describe", "nodes"],
                    "dry_run": False,
                    "auto_approve": True
                },
                "reason": "Check for node-level memory pressure that might cause OOMKills"
            })

            context["automated_actions"] = automated_actions
            logger.info(f"Generated {len(automated_actions)} automated actions for OOMKill")

        elif alert_type == "service_down":
            service_name = metadata.get("service_name", alert.service_name)
            service_status = await k8s.get_service_status(service_name, namespace)
            context["service_status"] = service_status

            # Check if pods are running
            if service_status.get("service", {}).get("endpoint_count", 0) == 0:
                context["issue"] = "No endpoints available for service"
                # Get pods matching service selector
                selector = service_status.get("service", {}).get("selector", {})
                if selector:
                    pods = await k8s.list_pods(namespace)
                    matching_pods = [
                        p for p in pods.get("pods", [])
                        if all(p.get("labels", {}).get(k) == v for k, v in selector.items())
                    ]
                    context["matching_pods"] = matching_pods

        elif alert_type == "deployment_failed":
            deployment_name = metadata.get("deployment_name")
            if deployment_name:
                deployment_status = await k8s.get_deployment_status(deployment_name, namespace)
                context["deployment_status"] = deployment_status

                # Check if rollback is needed
                if not deployment_status.get("deployment", {}).get("healthy", True):
                    context["automated_actions"] = [
                        {
                            "action": "rollback_deployment",
                            "confidence": 0.8,
                            "params": {
                                "deployment_name": deployment_name,
                                "namespace": namespace
                            },
                            "reason": "Deployment is unhealthy, rolling back to previous version"
                        }
                    ]

    except Exception as e:
        logger.error(f"Error gathering Kubernetes context: {e}")
        context["error"] = str(e)

    return context

