from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import faiss
import numpy as np

from review_agent.chunker import Chunk
from review_agent.embeddings import EmbeddingError, GeminiEmbeddingClient

logger = logging.getLogger(__name__)

METADATA_FILENAME = "metadata.json"
VECTORS_FILENAME = "vectors.npy"
INDEX_FILENAME = "index.faiss"
METADATA_VERSION = 1


@dataclass(slots=True)
class IndexBuildStats:
    total_chunks: int
    reused_chunks: int
    embedded_chunks: int


@dataclass(slots=True)
class SearchResult:
    chunk: Chunk
    score: float


class FaissVectorStore:
    def __init__(
        self,
        index_dir: Path,
        chunks: list[Chunk] | None = None,
        vectors: np.ndarray | None = None,
    ) -> None:
        self.index_dir = index_dir
        self.chunks = chunks or []
        self.vectors = vectors
        self._index: faiss.Index | None = None
        if self.chunks and self.vectors is not None and len(self.chunks) == len(self.vectors):
            self._rebuild_index()

    @classmethod
    def load(cls, index_dir: Path) -> FaissVectorStore | None:
        metadata_path = index_dir / METADATA_FILENAME
        vectors_path = index_dir / VECTORS_FILENAME
        index_path = index_dir / INDEX_FILENAME
        if not metadata_path.exists() or not vectors_path.exists() or not index_path.exists():
            return None

        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        documents = metadata.get("documents")
        if not isinstance(documents, list):
            raise ValueError("Vector store metadata is missing documents")
        chunks = [cls._chunk_from_payload(item) for item in documents]
        vectors = np.load(vectors_path)
        store = cls(index_dir=index_dir, chunks=chunks, vectors=vectors)
        store._index = faiss.read_index(str(index_path))
        return store

    @staticmethod
    def _chunk_from_payload(item: dict[str, Any]) -> Chunk:
        return Chunk(
            chunk_id=str(item["chunk_id"]),
            path=str(item["path"]),
            text=str(item["text"]),
            chunk_start=int(item["chunk_start"]),
            chunk_end=int(item["chunk_end"]),
            file_sha=str(item["file_sha"]),
            chunk_sha=str(item["chunk_sha"]),
        )

    def build_or_update(
        self,
        chunks: Sequence[Chunk],
        embedder: GeminiEmbeddingClient,
        provider_signature: str,
        batch_size: int,
    ) -> IndexBuildStats:
        self.index_dir.mkdir(parents=True, exist_ok=True)
        existing_vectors = self._load_cached_vectors(provider_signature)
        new_chunks = list(chunks)
        if not new_chunks:
            self.chunks = []
            self.vectors = np.zeros((0, 0), dtype=np.float32)
            self._index = None
            self._persist(provider_signature)
            return IndexBuildStats(total_chunks=0, reused_chunks=0, embedded_chunks=0)

        reused_chunks = 0
        embedded_chunks = 0
        vectors_by_chunk_sha: dict[str, np.ndarray] = {}
        missing_chunks: list[Chunk] = []
        for chunk in new_chunks:
            cached_vector = existing_vectors.get(chunk.chunk_sha)
            if cached_vector is None:
                missing_chunks.append(chunk)
                continue
            vectors_by_chunk_sha[chunk.chunk_sha] = cached_vector
            reused_chunks += 1

        if missing_chunks:
            logger.info("Embedding %s new chunks", len(missing_chunks))
        for start in range(0, len(missing_chunks), batch_size):
            batch = missing_chunks[start : start + batch_size]
            try:
                embeddings = embedder.embed_texts([chunk.text for chunk in batch], task_type="RETRIEVAL_DOCUMENT")
                if len(embeddings) != len(batch):
                    raise ValueError("Embedding provider returned a mismatched number of vectors")
                for chunk, embedding in zip(batch, embeddings, strict=True):
                    vectors_by_chunk_sha[chunk.chunk_sha] = np.asarray(embedding, dtype=np.float32)
                    embedded_chunks += 1
            except EmbeddingError as exc:
                logger.warning(
                    "Batch embedding failed for %s chunks; retrying individually: %s",
                    len(batch),
                    exc,
                )
                for chunk in batch:
                    try:
                        single_embedding = embedder.embed_texts([chunk.text], task_type="RETRIEVAL_DOCUMENT")
                        if len(single_embedding) != 1:
                            raise ValueError("Embedding provider returned a mismatched number of vectors")
                        vectors_by_chunk_sha[chunk.chunk_sha] = np.asarray(single_embedding[0], dtype=np.float32)
                        embedded_chunks += 1
                    except EmbeddingError as item_exc:
                        logger.warning(
                            "Skipping chunk %s (%s-%s) after embedding failure: %s",
                            chunk.path,
                            chunk.chunk_start,
                            chunk.chunk_end,
                            item_exc,
                        )

        indexed_chunks = [chunk for chunk in new_chunks if chunk.chunk_sha in vectors_by_chunk_sha]
        if not indexed_chunks:
            logger.warning("No repository chunks were embedded successfully; continuing with an empty vector index")
            self.chunks = []
            self.vectors = np.zeros((0, 0), dtype=np.float32)
            self._index = None
            self._persist(provider_signature)
            return IndexBuildStats(total_chunks=0, reused_chunks=reused_chunks, embedded_chunks=embedded_chunks)

        ordered_vectors = np.vstack([vectors_by_chunk_sha[chunk.chunk_sha] for chunk in indexed_chunks]).astype(
            np.float32
        )
        self.chunks = indexed_chunks
        self.vectors = ordered_vectors
        self._rebuild_index()
        self._persist(provider_signature)
        logger.info(
            "Vector index ready with %s chunks (%s reused, %s embedded)",
            len(indexed_chunks),
            reused_chunks,
            embedded_chunks,
        )
        return IndexBuildStats(
            total_chunks=len(indexed_chunks),
            reused_chunks=reused_chunks,
            embedded_chunks=embedded_chunks,
        )

    def _load_cached_vectors(self, provider_signature: str) -> dict[str, np.ndarray]:
        metadata_path = self.index_dir / METADATA_FILENAME
        vectors_path = self.index_dir / VECTORS_FILENAME
        if not metadata_path.exists() or not vectors_path.exists():
            return {}

        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata.get("version") != METADATA_VERSION:
            return {}
        if metadata.get("provider_signature") != provider_signature:
            logger.info("Ignoring cached vector store because provider configuration changed")
            return {}

        documents = metadata.get("documents")
        if not isinstance(documents, list):
            return {}
        vectors = np.load(vectors_path)
        if len(documents) != len(vectors):
            return {}

        cached: dict[str, np.ndarray] = {}
        for payload, vector in zip(documents, vectors, strict=True):
            if not isinstance(payload, dict):
                continue
            chunk_sha = payload.get("chunk_sha")
            if isinstance(chunk_sha, str):
                cached[chunk_sha] = np.asarray(vector, dtype=np.float32)
        return cached

    def _rebuild_index(self) -> None:
        if self.vectors is None or len(self.vectors) == 0:
            self._index = None
            return
        vectors = self.vectors.astype(np.float32, copy=True)
        faiss.normalize_L2(vectors)
        index = faiss.IndexFlatIP(vectors.shape[1])
        index.add(vectors)
        self._index = index
        self.vectors = vectors

    def _persist(self, provider_signature: str) -> None:
        metadata_path = self.index_dir / METADATA_FILENAME
        vectors_path = self.index_dir / VECTORS_FILENAME
        index_path = self.index_dir / INDEX_FILENAME
        documents = [chunk.to_metadata() | {"text": chunk.text} for chunk in self.chunks]
        metadata_path.write_text(
            json.dumps(
                {
                    "version": METADATA_VERSION,
                    "provider_signature": provider_signature,
                    "documents": documents,
                },
                indent=2,
                sort_keys=True,
            ),
            encoding="utf-8",
        )
        np.save(vectors_path, self.vectors if self.vectors is not None else np.zeros((0, 0), dtype=np.float32))
        if self._index is None:
            empty_index = faiss.IndexFlatIP(1)
            faiss.write_index(empty_index, str(index_path))
        else:
            faiss.write_index(self._index, str(index_path))

    def search(self, query_vector: Sequence[float], k: int) -> list[SearchResult]:
        if self._index is None or self.vectors is None or not self.chunks:
            return []
        vector = np.asarray([query_vector], dtype=np.float32)
        faiss.normalize_L2(vector)
        scores, indices = self._index.search(vector, min(k, len(self.chunks)))
        results: list[SearchResult] = []
        for score, index in zip(scores[0], indices[0], strict=True):
            if index < 0:
                continue
            results.append(SearchResult(chunk=self.chunks[int(index)], score=float(score)))
        return results
