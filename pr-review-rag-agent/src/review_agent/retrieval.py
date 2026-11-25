from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Protocol

from review_agent.diff_parser import ChangedFile, DiffHunk
from review_agent.embeddings import EmbeddingError
from review_agent.vector_store import FaissVectorStore, SearchResult

logger = logging.getLogger(__name__)


class QueryEmbedder(Protocol):
    def embed_texts(self, texts: list[str], *, task_type: str = "RETRIEVAL_DOCUMENT") -> list[list[float]]: ...


@dataclass(slots=True)
class HunkContext:
    file_path: str
    hunk_header: str
    query: str
    results: list[SearchResult]


def build_hunk_query(pr_title: str, pr_body: str, changed_file: ChangedFile, hunk: DiffHunk) -> str:
    changed_lines = ", ".join(str(line) for line in hunk.changed_line_numbers())
    pr_body_excerpt = pr_body.strip()[:1500]
    return (
        f"PR title: {pr_title.strip() or '(none)'}\n"
        f"PR body: {pr_body_excerpt or '(none)'}\n"
        f"Changed file: {changed_file.path}\n"
        f"Changed lines: {changed_lines or '(none)'}\n"
        "Relevant diff hunk:\n"
        f"{hunk.render()}"
    )


class ContextRetriever:
    def __init__(self, vector_store: FaissVectorStore, embedder: QueryEmbedder, top_k: int) -> None:
        self._vector_store = vector_store
        self._embedder = embedder
        self._top_k = top_k

    def retrieve_for_hunk(self, pr_title: str, pr_body: str, changed_file: ChangedFile, hunk: DiffHunk) -> HunkContext:
        query = build_hunk_query(pr_title, pr_body, changed_file, hunk)
        try:
            vectors = self._embedder.embed_texts([query], task_type="RETRIEVAL_QUERY")
        except EmbeddingError as exc:
            logger.warning(
                "Skipping contextual retrieval for %s %s because query embedding failed: %s",
                changed_file.path,
                hunk.header,
                exc,
            )
            return HunkContext(file_path=changed_file.path, hunk_header=hunk.header, query=query, results=[])
        if not vectors:
            logger.warning(
                "Skipping contextual retrieval for %s %s because no query embedding was returned",
                changed_file.path,
                hunk.header,
            )
            return HunkContext(file_path=changed_file.path, hunk_header=hunk.header, query=query, results=[])
        results = self._vector_store.search(vectors[0], self._top_k)
        logger.debug(
            "Retrieved %s context chunks for %s %s",
            len(results),
            changed_file.path,
            hunk.header,
        )
        return HunkContext(file_path=changed_file.path, hunk_header=hunk.header, query=query, results=results)
