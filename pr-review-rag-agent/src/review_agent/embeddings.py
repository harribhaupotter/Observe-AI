from __future__ import annotations

import logging
from collections.abc import Sequence

import httpx

from review_agent.config import ProviderConfig

logger = logging.getLogger(__name__)


class EmbeddingError(RuntimeError):
    """Raised when the embeddings provider returns an error."""


class GeminiEmbeddingClient:
    def __init__(self, provider: ProviderConfig) -> None:
        self._provider = provider
        self._client = httpx.Client(timeout=provider.timeout_seconds)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> GeminiEmbeddingClient:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def embed_texts(self, texts: Sequence[str], *, task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
        if not texts:
            return []

        logger.info("Requesting %s embeddings", len(texts))
        try:
            response = self._client.post(
                self._provider.batch_embed_contents_url,
                headers={
                    "x-goog-api-key": self._provider.api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "requests": [
                        {
                            "model": self._provider.embedding_model_resource_name,
                            "content": {"parts": [{"text": text}]},
                            "taskType": task_type,
                        }
                        for text in texts
                    ]
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise EmbeddingError(f"Embedding request failed: {exc}") from exc

        return parse_batch_embeddings_payload(response.json())


def parse_batch_embeddings_payload(payload: object) -> list[list[float]]:
    if not isinstance(payload, dict):
        raise EmbeddingError("Embedding response was not an object")

    data = payload.get("embeddings")
    if not isinstance(data, list):
        raise EmbeddingError("Embedding response did not contain an embeddings list")

    embeddings: list[list[float]] = []
    for item in data:
        if not isinstance(item, dict):
            raise EmbeddingError("Embedding response item was not an object")
        values = item.get("values")
        if not isinstance(values, list):
            raise EmbeddingError("Embedding response item was missing embedding values")
        embeddings.append([float(value) for value in values])
    return embeddings
