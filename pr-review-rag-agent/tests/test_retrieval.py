from __future__ import annotations

from pathlib import Path

from review_agent.chunker import Chunk
from review_agent.diff_parser import ChangedFile, DiffHunk, DiffLine
from review_agent.embeddings import EmbeddingError
from review_agent.retrieval import ContextRetriever
from review_agent.vector_store import FaissVectorStore


class FakeEmbedder:
    def embed_texts(self, texts: list[str], *, task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            lowered = text.lower()
            if "database" in lowered:
                vectors.append([1.0, 0.0, 0.0])
            elif "cache" in lowered:
                vectors.append([0.0, 1.0, 0.0])
            else:
                vectors.append([0.0, 0.0, 1.0])
        return vectors


class FailingQueryEmbedder:
    def embed_texts(self, texts: list[str], *, task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]:
        raise EmbeddingError("query rejected")


def make_chunk(path: str, text: str, chunk_sha: str) -> Chunk:
    return Chunk(
        chunk_id=f"{path}:{chunk_sha}",
        path=path,
        text=text,
        chunk_start=1,
        chunk_end=3,
        file_sha=f"file-{chunk_sha}",
        chunk_sha=chunk_sha,
    )


def test_retrieval_returns_most_relevant_chunk(tmp_path: Path) -> None:
    store = FaissVectorStore(tmp_path / "index")
    chunks = [
        make_chunk("db.py", "database transaction handling", "sha-1"),
        make_chunk("cache.py", "cache invalidation strategies", "sha-2"),
    ]
    store.build_or_update(chunks, FakeEmbedder(), provider_signature="test|embed", batch_size=8)

    changed_file = ChangedFile(path="src/service.py", valid_target_lines={10})
    hunk = DiffHunk(
        header="@@ -10,1 +10,1 @@",
        old_start=10,
        old_count=1,
        new_start=10,
        new_count=1,
    )
    hunk.valid_target_lines.add(10)
    hunk.lines.append(
        DiffLine(
            kind="add",
            text="query = database.fetch()",
            old_line=None,
            new_line=10,
        )
    )

    retriever = ContextRetriever(store, FakeEmbedder(), top_k=2)
    result = retriever.retrieve_for_hunk(
        "Improve DB logic",
        "Touches database flow",
        changed_file,
        hunk,
    )

    assert result.results[0].chunk.path == "db.py"


def test_retrieval_returns_empty_results_when_query_embedding_fails(tmp_path: Path) -> None:
    store = FaissVectorStore(tmp_path / "index")
    store.build_or_update(
        [make_chunk("db.py", "database transaction handling", "sha-1")],
        FakeEmbedder(),
        provider_signature="test|embed",
        batch_size=8,
    )

    changed_file = ChangedFile(path="src/service.py", valid_target_lines={10})
    hunk = DiffHunk(
        header="@@ -10,1 +10,1 @@",
        old_start=10,
        old_count=1,
        new_start=10,
        new_count=1,
    )

    retriever = ContextRetriever(store, FailingQueryEmbedder(), top_k=2)
    result = retriever.retrieve_for_hunk(
        "Improve DB logic",
        "Touches database flow",
        changed_file,
        hunk,
    )

    assert result.results == []
