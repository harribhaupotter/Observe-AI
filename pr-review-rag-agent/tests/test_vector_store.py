from __future__ import annotations

from pathlib import Path

from review_agent.chunker import Chunk
from review_agent.embeddings import EmbeddingError
from review_agent.vector_store import FaissVectorStore


class CountingEmbedder:
    def __init__(self) -> None:
        self.calls = 0

    def embed_texts(self, texts: list[str], *, task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
        self.calls += len(texts)
        return [[float(len(text)), 1.0, 0.0] for text in texts]


class PartiallyFailingEmbedder:
    def embed_texts(self, texts: list[str], *, task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
        if len(texts) > 1:
            raise EmbeddingError("batch rejected")
        text = texts[0]
        if "bad-sha" in text:
            raise EmbeddingError("single item rejected")
        return [[float(len(text)), 1.0, 0.0]]


def make_chunk(chunk_sha: str) -> Chunk:
    return Chunk(
        chunk_id=f"chunk:{chunk_sha}",
        path="src/example.py",
        text=f"content for {chunk_sha}",
        chunk_start=1,
        chunk_end=2,
        file_sha="file-sha",
        chunk_sha=chunk_sha,
    )


def test_vector_store_reuses_cached_embeddings(tmp_path: Path) -> None:
    chunks = [make_chunk("sha-1"), make_chunk("sha-2")]
    signature = "https://example.test|embed-small"

    first_embedder = CountingEmbedder()
    first_store = FaissVectorStore(tmp_path / "index")
    first_stats = first_store.build_or_update(chunks, first_embedder, signature, batch_size=2)

    second_embedder = CountingEmbedder()
    second_store = FaissVectorStore(tmp_path / "index")
    second_stats = second_store.build_or_update(chunks, second_embedder, signature, batch_size=2)

    assert first_stats.embedded_chunks == 2
    assert second_stats.embedded_chunks == 0
    assert second_stats.reused_chunks == 2
    assert first_embedder.calls == 2
    assert second_embedder.calls == 0


def test_vector_store_skips_chunks_that_still_fail_after_batch_fallback(tmp_path: Path) -> None:
    chunks = [make_chunk("good-sha"), make_chunk("bad-sha")]

    store = FaissVectorStore(tmp_path / "index")
    stats = store.build_or_update(
        chunks,
        PartiallyFailingEmbedder(),
        provider_signature="https://example.test|embed-small",
        batch_size=2,
    )

    assert stats.total_chunks == 1
    assert stats.embedded_chunks == 1
    assert [chunk.chunk_sha for chunk in store.chunks] == ["good-sha"]
