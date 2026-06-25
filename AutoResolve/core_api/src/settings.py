"""Runtime configuration, read from environment variables (and an optional .env)."""

from dotenv import load_dotenv
from pydantic import Field
from pydantic_settings import BaseSettings


class Config(BaseSettings):
    """Application configuration."""

    # Gemini
    gemini_api_key: str = Field("", env="GEMINI_API_KEY")
    gemini_model: str = Field("gemini-3.5-flash-lite", env="GEMINI_MODEL")

    log_level: str = Field("INFO", env="LOG_LEVEL")

    # AI agent master switch. The dashboard toggle can only narrow it.
    ai_agent_enabled: bool = Field(True, env="AI_AGENT_ENABLED")

    # Kubernetes
    k8s_enabled: bool = Field(True, env="K8S_ENABLED")
    k8s_context: str = Field("default", env="K8S_CONTEXT")
    k8s_namespace: str = Field("default", env="K8S_NAMESPACE")
    # Deployment-level ceiling for cluster-changing actions (restart, scale).
    # YOLO mode and manual actions both need it to be true.
    k8s_enable_destructive_operations: bool = Field(False, env="K8S_ENABLE_DESTRUCTIVE_OPERATIONS")

    # Prometheus / Grafana
    prometheus_url: str = Field("http://localhost:9090", env="PROMETHEUS_URL")
    grafana_url: str | None = Field(None, env="GRAFANA_URL")

    # Dashboard base URL, used for links in Slack messages
    dashboard_url: str = Field("http://localhost:3000", env="DASHBOARD_URL")

    # Slack
    slack_webhook_url: str | None = Field(None, env="SLACK_WEBHOOK_URL")
    slack_bot_token: str | None = Field(None, env="SLACK_BOT_TOKEN")
    slack_channel: str = Field("#oncall", env="SLACK_CHANNEL")
    slack_channel_id: str | None = Field(None, env="SLACK_CHANNEL_ID")
    slack_enabled: bool = Field(False, env="SLACK_ENABLED")

    # API server
    api_host: str = Field("0.0.0.0", env="API_HOST")
    api_port: int = Field(8000, env="API_PORT")
    api_reload: bool = Field(False, env="API_RELOAD")
    api_workers: int = Field(1, env="API_WORKERS")
    api_log_level: str = Field("info", env="API_LOG_LEVEL")
    cors_origins: str = Field("http://localhost:3000", env="CORS_ORIGINS")

    # Database
    database_url: str | None = Field(None, env="DATABASE_URL")
    postgres_url: str | None = Field(None, env="POSTGRES_URL")

    debug: bool = Field(False, env="DEBUG")
    environment: str = Field("production", env="ENVIRONMENT")

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        case_sensitive = False
        extra = "ignore"

    def get(self, key: str, default=None):
        """Get config value by key."""
        return getattr(self, key.lower(), default)


_config: Config | None = None


def load_runtime_settings() -> Config:
    """Get the application configuration singleton."""
    global _config
    if _config is None:
        # Load environment files in order of preference
        import os

        # First try to load from environment-specific file
        node_env = os.getenv("NODE_ENV", "production")
        env_files = [
            f".env.{node_env}",  # .env.development, .env.local, etc.
            ".env.local",       # Local development
            ".env"              # Default fallback
        ]

        for env_file in env_files:
            if load_dotenv(env_file):
                print(f"Loaded config from {env_file}")
                break
        else:
            # Also try to load default .env
            load_dotenv()

        _config = Config()
    return _config


def reset_config() -> None:
    """Reset the configuration singleton (useful for testing)."""
    global _config
    _config = None
