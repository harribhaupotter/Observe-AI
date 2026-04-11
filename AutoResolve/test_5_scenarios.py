import json
import urllib.request
import time

BASE_URL = "http://localhost:8000/api/v1/incidents/"

SCENARIOS = [
    {
        "name": "High CPU",
        "payload": {
            "title": "High CPU detected on cpu-demo",
            "description": "CPU utilization has exceeded 90% threshold",
            "severity": "high",
            "service_name": "cpu-demo",
            "alert_source": "grafana",
            "metadata": {
                "cpu_percent": 95,
                "pod_name": "cpu-demo-6bcb98577-44jgd",
                "deployment_name": "cpu-demo",
                "namespace": "default"
            }
        }
    },
    {
        "name": "Disk Full",
        "payload": {
            "title": "Disk Space Critical on disk-demo",
            "description": "Free space is less than 5%",
            "severity": "critical",
            "service_name": "disk-demo",
            "alert_source": "prometheus",
            "metadata": {
                "disk_percent": 97,
                "pod_name": "disk-demo-7d568c4ffb-gpwrq",
                "deployment_name": "disk-demo",
                "namespace": "default"
            }
        }
    },
    {
        "name": "API Failure",
        "payload": {
            "title": "500 Internal Server Errors Spiking on api-demo",
            "description": "High API error rate observed",
            "severity": "high",
            "service_name": "api-demo",
            "alert_source": "datadog",
            "metadata": {
                "error_rate_percent": 25,
                "http_status": 500,
                "pod_name": "api-demo-784cf84dd-27gst",
                "deployment_name": "api-demo",
                "namespace": "default",
                "fallback_service": "api-demo-fallback"
            }
        }
    },
    {
        "name": "Service Down",
        "payload": {
            "title": "CrashLoopBackOff on svc-demo",
            "description": "The service is crashing continuously",
            "severity": "critical",
            "service_name": "svc-demo",
            "alert_source": "kubernetes",
            "metadata": {
                "restart_count": 5,
                "pod_name": "svc-demo-77bdd975fb-wc4sj",
                "deployment_name": "svc-demo",
                "namespace": "default"
            }
        }
    },
    {
        "name": "Repeated Failure",
        "payload": {
            "title": "Repeated Failure — esc-demo",
            "description": "Auto-fix threshold exceeded",
            "severity": "critical",
            "service_name": "esc-demo",
            "alert_source": "kubernetes",
            "metadata": {
                "restart_count": 12,
                "auto_fix_attempts": 3,
                "pod_name": "esc-demo-77d4988ccb-fx4cv",
                "deployment_name": "esc-demo",
                "namespace": "default"
            }
        }
    }
]

def trigger_incidents():
    headers = {'Content-Type': 'application/json'}
    for s in SCENARIOS:
        print(f"Triggering Scenario: {s['name']}")
        data = json.dumps(s['payload']).encode('utf-8')
        req = urllib.request.Request(BASE_URL, data=data, headers=headers, method='POST')
        try:
            with urllib.request.urlopen(req, timeout=30.0) as resp:
                if resp.status == 201:
                    resp_body = json.loads(resp.read().decode('utf-8'))
                    print(f"  ✅ Created Incident ID: {resp_body.get('id')}")
                else:
                    print(f"  ❌ Failed: {resp.status} - {resp.read().decode('utf-8')}")
        except urllib.error.HTTPError as e:
            print(f"  ❌ HTTP Error: {e.code} - {e.read().decode('utf-8')}")
        except Exception as e:
            print(f"  ❌ Error: {e}")

        time.sleep(2)

    print("\nAll incidents triggered.")

if __name__ == "__main__":
    trigger_incidents()
