from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

DEFAULT_GEMINI_API_BASE: Final[str] = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_EMBEDDING_MODEL: Final[str] = "gemini-embedding-001"
DEFAULT_GEMINI_CHAT_MODEL: Final[str] = "gemini-3.5-flash-lite"

DEFAULT_EXCLUDE_DIRS: Final[tuple[str, ...]] = (
    ".git",
    ".hg",
    ".svn",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".review_agent",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
)


class ConfigError(RuntimeError):
    """Raised when required configuration is missing or invalid."""


@dataclass(slots=True)
class ProviderConfig:
    api_key: str
    base_url: str = DEFAULT_GEMINI_API_BASE
    embedding_model: str = DEFAULT_GEMINI_EMBEDDING_MODEL
    chat_model: str = DEFAULT_GEMINI_CHAT_MODEL
    timeout_seconds: float = 60.0

    @property
    def embedding_model_resource_name(self) -> str:
        if self.embedding_model.startswith("models/"):
            return self.embedding_model
        return f"models/{self.embedding_model}"

    @property
    def chat_model_resource_name(self) -> str:
        if self.chat_model.startswith("models/"):
            return self.chat_model
        return f"models/{self.chat_model}"

    @property
    def batch_embed_contents_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/{self.embedding_model_resource_name}:batchEmbedContents"

    @property
    def generate_content_url(self) -> str:
        return f"{self.base_url.rstrip('/')}/{self.chat_model_resource_name}:generateContent"

    @property
    def signature(self) -> str:
        return f"{self.base_url}|{self.embedding_model}|{self.chat_model}"


@dataclass(slots=True)
class ReviewAgentConfig:
    repo_root: Path
    github_token: str | None
    provider: ProviderConfig
    index_dir: Path
    chunk_lines: int = 120
    chunk_overlap: int = 30
    retrieve_k: int = 8
    embedding_batch_size: int = 24
    max_file_bytes: int = 256_000
    exclude_dirs: tuple[str, ...] = field(default_factory=lambda: DEFAULT_EXCLUDE_DIRS)


def _read_optional_env(names: tuple[str, ...], default: str) -> str:
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    return default


def _read_required_env(names: tuple[str, ...]) -> str:
    for name in names:
        value = os.getenv(name)
        if value:
            return value
    joined = ", ".join(names)
    raise ConfigError(f"Missing required environment variable: one of {joined}")


def load_config(repo_root: str | Path | None = None, require_provider: bool = True) -> ReviewAgentConfig:
    resolved_repo_root = Path(repo_root or os.getcwd()).resolve()
    provider = ProviderConfig(
        api_key=(
            _read_required_env(("GEMINI_API_KEY", "LLM_API_KEY"))
            if require_provider
            else _read_optional_env(("GEMINI_API_KEY", "LLM_API_KEY"), "")
        ),
        base_url=_read_optional_env(("GEMINI_API_BASE", "LLM_API_BASE_URL"), DEFAULT_GEMINI_API_BASE),
        embedding_model=_read_optional_env(
            ("GEMINI_EMBEDDING_MODEL", "EMBEDDING_MODEL"),
            DEFAULT_GEMINI_EMBEDDING_MODEL,
        ),
        chat_model=_read_optional_env(("GEMINI_CHAT_MODEL", "CHAT_MODEL"), DEFAULT_GEMINI_CHAT_MODEL),
        timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "60")),
    )
    return ReviewAgentConfig(
        repo_root=resolved_repo_root,
        github_token=os.getenv("GITHUB_TOKEN"),
        provider=provider,
        index_dir=resolved_repo_root / os.getenv("REVIEW_AGENT_INDEX_DIR", ".review_agent/index"),
        chunk_lines=int(os.getenv("REVIEW_AGENT_CHUNK_LINES", "120")),
        chunk_overlap=int(os.getenv("REVIEW_AGENT_CHUNK_OVERLAP", "30")),
        retrieve_k=int(os.getenv("REVIEW_AGENT_TOP_K", "8")),
        embedding_batch_size=int(os.getenv("REVIEW_AGENT_EMBEDDING_BATCH_SIZE", "24")),
        max_file_bytes=int(os.getenv("REVIEW_AGENT_MAX_FILE_BYTES", "256000")),
    )


def require_github_token(config: ReviewAgentConfig) -> str:
    if not config.github_token:
        raise ConfigError("Missing required environment variable: GITHUB_TOKEN")
    return config.github_token
