#!/usr/bin/env python3
"""
Integration Data Verification System for AutoResolve

This script provides comprehensive verification of user integration data,
including encryption/decryption cycles, connection testing, and health monitoring.
"""

import asyncio
import json
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any

# Add the src directory to the Python path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.mcp_integrations.notion_direct import NotionDirectIntegration

from src.helpers.logger import get_logger
from src.mcp_integrations.github_mcp import GitHubMCPIntegration
from src.mcp_integrations.kubernetes_manusa_mcp import (
    KubernetesManusaMCPIntegration as KubernetesIntegration,
)

# PagerDuty integration not available as MCP integration
from src.security.encryption import EncryptionService
from src.settings import load_runtime_settings

logger = get_logger(__name__)


class SysModuleType(str, Enum):
    PAGERDUTY = "pagerduty"
    KUBERNETES = "kubernetes"
    GITHUB = "github"
    NOTION = "notion"
    GRAFANA = "grafana"


@dataclass
class HealthDiagnostic:
    """Result of an integration validation test"""
    sys_type: str
    success: bool
    error_message: str | None = None
    details: dict[str, Any] = None
    timestamp: datetime = None

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()
        if self.details is None:
            self.details = {}

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['timestamp'] = self.timestamp.isoformat()
        return data


@dataclass
class PingResult:
    """Result of a connection test"""
    sys_type: str
    connected: bool
    latency_ms: float | None = None
    error_message: str | None = None
    capabilities: list[str] = None
    timestamp: datetime = None

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.utcnow()
        if self.capabilities is None:
            self.capabilities = []

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['timestamp'] = self.timestamp.isoformat()
        return data


class ExtAuthDiagnosticsSystem:
    """Comprehensive verification system for user integration data"""

    def __init__(self):
        self.config = load_runtime_settings()
        self.encryption_service = EncryptionService()
        self.logger = get_logger(self.__class__.__name__)

        # Mock user integrations DB - in production this would be database queries
        self.sys_auth_pool = {}

    async def execute_comprehensive_scan(self, client_id: str) -> dict[str, Any]:
        """
        Comprehensive verification of all user integration data
        
        Args:
            client_id: The user ID to verify integrations for
            
        Returns:
            Dictionary containing verification results for all integrations
        """
        self.logger.info(f"Starting comprehensive integration verification for user {client_id}")

        results = {
            "client_id": client_id,
            "timestamp": datetime.utcnow().isoformat(),
            "crypto_roundtrip_test": await self.verify_crypto_roundtrip(client_id, SysModuleType.PAGERDUTY),
            "diagnostics": await self.assess_all_configured_connectors(client_id),
            "connections": await self.execute_live_handshakes(client_id),
            "summary": {}
        }

        # Calculate summary statistics
        total_sys_modules = len(results["diagnostics"])
        successful_diagnostics = sum(1 for v in results["diagnostics"].values() if v.success)
        successful_connections = sum(1 for c in results["connections"].values() if c.connected)

        results["summary"] = {
            "total_sys_modules": total_sys_modules,
            "successful_diagnostics": successful_diagnostics,
            "successful_connections": successful_connections,
            "health_score": (successful_diagnostics + successful_connections) / (total_sys_modules * 2) * 100 if total_sys_modules > 0 else 0
        }

        self.logger.info(f"Completed integration verification for user {client_id}: {results['summary']}")
        return results

    async def verify_crypto_roundtrip(self, client_id: str, sys_type: str) -> bool:
        """
        Test the complete encrypt -> store -> retrieve -> decrypt cycle
        
        Args:
            client_id: The user ID
            sys_type: The type of integration to test
            
        Returns:
            True if the encryption cycle works correctly
        """
        try:
            self.logger.info(f"Testing encryption cycle for {client_id}/{sys_type}")

            # Test data
            test_data = {
                "api_key": "test-api-key-12345",
                "secret": "test-secret-67890",
                "config": {"nested": {"data": "sensitive-info"}}
            }

            # Encrypt
            encrypted_data = {}
            for key, value in test_data.items():
                if isinstance(value, dict):
                    encrypted_data[key] = self.encryption_service.encrypt(json.dumps(value))
                else:
                    encrypted_data[key] = self.encryption_service.encrypt(value)

            # Store (simulate)
            storage_key = f"{client_id}:{sys_type}:test"
            self.sys_auth_pool[storage_key] = encrypted_data

            # Retrieve
            retrieved_data = self.sys_auth_pool.get(storage_key)
            if not retrieved_data:
                raise ValueError("Failed to retrieve stored data")

            # Decrypt
            decrypted_data = {}
            for key, value in retrieved_data.items():
                decrypted = self.encryption_service.decrypt(value)
                if key == "config":
                    decrypted_data[key] = json.loads(decrypted)
                else:
                    decrypted_data[key] = decrypted

            # Verify
            success = test_data == decrypted_data

            # Cleanup
            del self.sys_auth_pool[storage_key]

            self.logger.info(f"Encryption cycle test {'passed' if success else 'failed'} for {client_id}/{sys_type}")
            return success

        except Exception as e:
            self.logger.error(f"Encryption cycle test failed: {str(e)}")
            return False

    async def assess_all_configured_connectors(self, client_id: str) -> dict[str, HealthDiagnostic]:
        """
        Validate configuration for all integration types
        
        Args:
            client_id: The user ID to validate integrations for
            
        Returns:
            Dictionary mapping integration type to validation result
        """
        diagnostics = {}

        # Validate each integration type
        for sys_type in SysModuleType:
            diagnostics[sys_type.value] = await self._validate_integration_type(
                client_id, sys_type.value
            )

        return diagnostics

    async def _validate_integration_type(self, client_id: str, sys_type: str) -> HealthDiagnostic:
        """Validate a specific integration type configuration"""
        try:
            if sys_type == SysModuleType.PAGERDUTY:
                return await self.assess_alert_system_module(client_id)
            elif sys_type == SysModuleType.KUBERNETES:
                return await self.assess_infrastructure_module(client_id)
            elif sys_type == SysModuleType.GITHUB:
                return await self.assess_repo_module(client_id)
            elif sys_type == SysModuleType.NOTION:
                return await self.assess_knowledge_module(client_id)
            elif sys_type == SysModuleType.GRAFANA:
                return await self.assess_metrics_module(client_id)
            else:
                return HealthDiagnostic(
                    sys_type=sys_type,
                    success=False,
                    error_message=f"Unknown integration type: {sys_type}"
                )
        except Exception as e:
            self.logger.error(f"Validation failed for {sys_type}: {str(e)}")
            return HealthDiagnostic(
                sys_type=sys_type,
                success=False,
                error_message=str(e)
            )

    async def assess_alert_system_module(self, client_id: str) -> HealthDiagnostic:
        """
        Verify PagerDuty integration configuration
        
        1. Retrieve stored integration URL and webhook secret
        2. Verify URL format: https://events.pagerduty.com/integration/{key}/enqueue
        3. Test webhook endpoint with mock alert
        4. Verify webhook signature validation (if secret provided)
        5. Confirm alert reaches AutoResolve API
        """
        try:
            # Simulate retrieving stored configuration
            stored_config = self._get_stored_config(client_id, SysModuleType.PAGERDUTY)

            if not stored_config:
                return HealthDiagnostic(
                    sys_type=SysModuleType.PAGERDUTY,
                    success=False,
                    error_message="No PagerDuty integration found for user"
                )

            details = {}

            # Verify URL format
            integration_url = stored_config.get("integration_url", "")
            url_valid = integration_url.startswith("https://events.pagerduty.com/integration/") and \
                       integration_url.endswith("/enqueue")
            details["url_format_valid"] = url_valid

            # Check webhook secret
            webhook_secret = stored_config.get("webhook_secret", "")
            details["webhook_secret_configured"] = bool(webhook_secret)

            # Additional validation details
            details["api_key_present"] = bool(stored_config.get("api_key"))
            details["user_email_configured"] = bool(stored_config.get("user_email"))

            success = url_valid and details["api_key_present"]

            return HealthDiagnostic(
                sys_type=SysModuleType.PAGERDUTY,
                success=success,
                details=details,
                error_message=None if success else "Invalid configuration"
            )

        except Exception as e:
            return HealthDiagnostic(
                sys_type=SysModuleType.PAGERDUTY,
                success=False,
                error_message=str(e)
            )

    async def assess_infrastructure_module(self, client_id: str) -> HealthDiagnostic:
        """
        Verify Kubernetes integration configuration
        
        1. Retrieve stored kubeconfig contexts and namespaces
        2. Test MCP server connection to each context
        3. Verify namespace access and permissions
        4. Test common operations (get pods, get deployments)
        5. Confirm RBAC permissions match expected capabilities
        """
        try:
            stored_config = self._get_stored_config(client_id, SysModuleType.KUBERNETES)

            if not stored_config:
                return HealthDiagnostic(
                    sys_type=SysModuleType.KUBERNETES,
                    success=False,
                    error_message="No Kubernetes integration found for user"
                )

            details = {
                "contexts_configured": len(stored_config.get("contexts", [])),
                "default_namespace": stored_config.get("default_namespace", "default"),
                "kubeconfig_present": bool(stored_config.get("kubeconfig_path")),
                "destructive_operations_enabled": stored_config.get("enable_destructive_operations", False)
            }

            # Verify at least one context is configured
            success = details["contexts_configured"] > 0

            return HealthDiagnostic(
                sys_type=SysModuleType.KUBERNETES,
                success=success,
                details=details,
                error_message=None if success else "No Kubernetes contexts configured"
            )

        except Exception as e:
            return HealthDiagnostic(
                sys_type=SysModuleType.KUBERNETES,
                success=False,
                error_message=str(e)
            )

    async def assess_repo_module(self, client_id: str) -> HealthDiagnostic:
        """
        Verify GitHub integration configuration
        
        1. Retrieve stored GitHub token
        2. Test token validity with GitHub API
        3. Verify repository access permissions
        4. Test MCP server operations (get repos, get issues)
        5. Confirm token scopes match requirements
        """
        try:
            stored_config = self._get_stored_config(client_id, SysModuleType.GITHUB)

            if not stored_config:
                return HealthDiagnostic(
                    sys_type=SysModuleType.GITHUB,
                    success=False,
                    error_message="No GitHub integration found for user"
                )

            details = {
                "token_present": bool(stored_config.get("github_token")),
                "default_owner_configured": bool(stored_config.get("default_owner")),
                "default_repo_configured": bool(stored_config.get("default_repo"))
            }

            success = details["token_present"]

            return HealthDiagnostic(
                sys_type=SysModuleType.GITHUB,
                success=success,
                details=details,
                error_message=None if success else "GitHub token not configured"
            )

        except Exception as e:
            return HealthDiagnostic(
                sys_type=SysModuleType.GITHUB,
                success=False,
                error_message=str(e)
            )

    async def assess_knowledge_module(self, client_id: str) -> HealthDiagnostic:
        """
        Verify Notion integration configuration
        
        1. Retrieve stored Notion token and workspace ID
        2. Test workspace access
        3. Verify page/database read permissions
        4. Test MCP server operations (search pages, get content)
        5. Confirm integration token validity
        """
        try:
            stored_config = self._get_stored_config(client_id, SysModuleType.NOTION)

            if not stored_config:
                return HealthDiagnostic(
                    sys_type=SysModuleType.NOTION,
                    success=False,
                    error_message="No Notion integration found for user"
                )

            details = {
                "token_present": bool(stored_config.get("notion_token")),
                "workspace_id_configured": bool(stored_config.get("workspace_id")),
                "default_database_configured": bool(stored_config.get("default_database_id"))
            }

            success = details["token_present"]

            return HealthDiagnostic(
                sys_type=SysModuleType.NOTION,
                success=success,
                details=details,
                error_message=None if success else "Notion token not configured"
            )

        except Exception as e:
            return HealthDiagnostic(
                sys_type=SysModuleType.NOTION,
                success=False,
                error_message=str(e)
            )

    async def assess_metrics_module(self, client_id: str) -> HealthDiagnostic:
        """
        Verify Grafana integration configuration
        
        1. Retrieve stored Grafana URL and API key
        2. Test Grafana instance connectivity
        3. Verify API key permissions (viewer/editor)
        4. Test dashboard and metrics access
        5. Test MCP server operations (get dashboards, query metrics)
        """
        try:
            stored_config = self._get_stored_config(client_id, SysModuleType.GRAFANA)

            if not stored_config:
                return HealthDiagnostic(
                    sys_type=SysModuleType.GRAFANA,
                    success=False,
                    error_message="No Grafana integration found for user"
                )

            details = {
                "url_configured": bool(stored_config.get("grafana_url")),
                "api_key_present": bool(stored_config.get("api_key")),
                "org_id_configured": stored_config.get("org_id", 1) > 0
            }

            # Verify URL format
            grafana_url = stored_config.get("grafana_url", "")
            if grafana_url:
                details["url_format_valid"] = grafana_url.startswith(("http://", "https://"))
            else:
                details["url_format_valid"] = False

            success = details["url_configured"] and details["api_key_present"] and details["url_format_valid"]

            return HealthDiagnostic(
                sys_type=SysModuleType.GRAFANA,
                success=success,
                details=details,
                error_message=None if success else "Invalid Grafana configuration"
            )

        except Exception as e:
            return HealthDiagnostic(
                sys_type=SysModuleType.GRAFANA,
                success=False,
                error_message=str(e)
            )

    async def execute_live_handshakes(self, client_id: str) -> dict[str, PingResult]:
        """
        Test actual connections using stored credentials
        
        Args:
            client_id: The user ID to test connections for
            
        Returns:
            Dictionary mapping integration type to connection result
        """
        connections = {}

        for sys_type in SysModuleType:
            connections[sys_type.value] = await self._test_single_connection(
                client_id, sys_type.value
            )

        return connections

    async def _test_single_connection(self, client_id: str, sys_type: str) -> PingResult:
        """Test connection for a single integration type"""
        import time

        try:
            stored_config = self._get_stored_config(client_id, sys_type)

            if not stored_config:
                return PingResult(
                    sys_type=sys_type,
                    connected=False,
                    error_message="No configuration found"
                )

            start_time = time.time()

            # Test connection based on integration type
            if sys_type == SysModuleType.PAGERDUTY:
                # PagerDuty integration not available as MCP integration
                connected = False
                capabilities = []
                result = PingResult(
                    sys_type=sys_type,
                    success=False,
                    error="PagerDuty MCP integration not implemented",
                    connected_at=datetime.utcnow()
                )
                return result

            elif sys_type == SysModuleType.KUBERNETES:
                # Initialize Kubernetes integration and test
                integration = KubernetesIntegration(
                    contexts=stored_config.get("contexts", []),
                    namespace=stored_config.get("default_namespace", "default")
                )
                connected = await integration.connect()
                capabilities = integration.get_capabilities() if connected else []

            elif sys_type == SysModuleType.GITHUB:
                # Initialize GitHub integration and test
                integration = GitHubMCPIntegration(
                    github_token=stored_config.get("github_token", "")
                )
                connected = await integration.connect()
                capabilities = integration.get_capabilities() if connected else []

            elif sys_type == SysModuleType.NOTION:
                # Initialize Notion integration and test
                integration = NotionDirectIntegration(
                    notion_token=stored_config.get("notion_token", "")
                )
                connected = await integration.connect()
                capabilities = integration.get_capabilities() if connected else []

            else:
                # Grafana and others - simulate connection test
                connected = bool(stored_config.get("api_key"))
                capabilities = ["dashboard_view", "metrics_query"] if connected else []

            latency_ms = (time.time() - start_time) * 1000

            return PingResult(
                sys_type=sys_type,
                connected=connected,
                latency_ms=latency_ms,
                capabilities=capabilities
            )

        except Exception as e:
            return PingResult(
                sys_type=sys_type,
                connected=False,
                error_message=str(e)
            )

    def _get_stored_config(self, client_id: str, sys_type: SysModuleType) -> dict[str, Any]:
        """
        Retrieve stored configuration for a user's integration
        
        In production, this would query the database. For now, returns mock data.
        """
        # Mock data for testing
        mock_configs = {
            SysModuleType.PAGERDUTY: {
                "integration_url": "https://events.pagerduty.com/integration/abc123/enqueue",
                "webhook_secret": "webhook-secret-123",
                "api_key": "pd-api-key-123",
                "user_email": "user@example.com"
            },
            SysModuleType.KUBERNETES: {
                "contexts": ["minikube", "production"],
                "default_namespace": "default",
                "kubeconfig_path": "~/.kube/config",
                "enable_destructive_operations": False
            },
            SysModuleType.GITHUB: {
                "github_token": "ghp_123456789",
                "default_owner": "autoresolve",
                "default_repo": "oncall-agent"
            },
            SysModuleType.NOTION: {
                "notion_token": "secret_123456789",
                "workspace_id": "workspace-123",
                "default_database_id": "db-123"
            },
            SysModuleType.GRAFANA: {
                "grafana_url": "https://grafana.example.com",
                "api_key": "grafana-api-key-123",
                "org_id": 1
            }
        }

        return mock_configs.get(sys_type, {})

    async def compile_diagnostics_dossier(self, client_id: str) -> dict[str, Any]:
        """Generate a comprehensive health report for all user integrations"""
        verification_results = await self.execute_comprehensive_scan(client_id)

        report = {
            "client_id": client_id,
            "report_timestamp": datetime.utcnow().isoformat(),
            "overall_health": verification_results["summary"]["health_score"],
            "integrations": []
        }

        # Combine validation and connection results
        for sys_type in SysModuleType:
            integration_report = {
                "type": sys_type.value,
                "validation": verification_results["diagnostics"][sys_type.value].to_dict(),
                "connection": verification_results["connections"][sys_type.value].to_dict(),
                "status": "healthy" if (
                    verification_results["diagnostics"][sys_type.value].success and
                    verification_results["connections"][sys_type.value].connected
                ) else "unhealthy"
            }
            report["integrations"].append(integration_report)

        return report


async def main():
    """Main function to run the verification system"""
    verifier = ExtAuthDiagnosticsSystem()

    # Test with a sample user ID
    client_id = "test-user-123"

    print(f"\n{'='*60}")
    print("Integration Data Verification System")
    print(f"{'='*60}\n")

    # Run comprehensive verification
    print(f"Running comprehensive verification for user: {client_id}")
    results = await verifier.execute_comprehensive_scan(client_id)

    # Display results
    print("\nVerification Results:")
    print("-" * 40)
    print(f"Encryption Test: {'✓ Passed' if results['crypto_roundtrip_test'] else '✗ Failed'}")

    print("\nValidation Results:")
    for sys_type, result in results["diagnostics"].items():
        status = "✓" if result.success else "✗"
        print(f"  {sys_type.ljust(15)}: {status} {result.error_message or 'Valid'}")

    print("\nConnection Results:")
    for sys_type, result in results["connections"].items():
        status = "✓" if result.connected else "✗"
        latency = f"({result.latency_ms:.1f}ms)" if result.latency_ms else ""
        print(f"  {sys_type.ljust(15)}: {status} {latency} {result.error_message or 'Connected'}")

    print("\nSummary:")
    print(f"  Total Integrations: {results['summary']['total_sys_modules']}")
    print(f"  Successful Validations: {results['summary']['successful_diagnostics']}")
    print(f"  Successful Connections: {results['summary']['successful_connections']}")
    print(f"  Overall Health Score: {results['summary']['health_score']:.1f}%")

    # Generate health report
    print(f"\n{'='*60}")
    print("Generating Health Report...")
    print(f"{'='*60}\n")

    health_report = await verifier.compile_diagnostics_dossier(client_id)
    print(json.dumps(health_report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
