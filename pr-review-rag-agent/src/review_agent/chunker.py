from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

BINARY_EXTENSIONS = {
    ".7z",
    ".a",
    ".bin",
    ".bmp",
    ".class",
    ".dll",
    ".dylib",
    ".exe",
    ".gif",
    ".gz",
    ".ico",
    ".jar",
    ".jpeg",
    ".jpg",
    ".mp3",
    ".mp4",
    ".pdf",
    ".png",
    ".pyc",
    ".so",
    ".tar",
    ".tif",
    ".tiff",
    ".ttf",
    ".wasm",
    ".woff",
    ".woff2",
    ".zip",
}


@dataclass(slots=True)
class Chunk:
    chunk_id: str
    path: str
    text: str
    chunk_start: int
    chunk_end: int
    file_sha: str
    chunk_sha: str

    def to_metadata(self) -> dict[str, str | int]:
        return {
            "chunk_id": self.chunk_id,
            "path": self.path,
            "chunk_start": self.chunk_start,
            "chunk_end": self.chunk_end,
            "file_sha": self.file_sha,
            "chunk_sha": self.chunk_sha,
        }


@dataclass(slots=True)
class SourceDocument:
    path: str
    content: str


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def discover_source_documents(
    repo_root: Path,
    exclude_dirs: Iterable[str],
    max_file_bytes: int,
) -> list[SourceDocument]:
    excluded = set(exclude_dirs)
    documents: list[SourceDocument] = []
    for path in sorted(repo_root.rglob("*")):
        if not path.is_file():
            continue
        if any(part in excluded for part in path.relative_to(repo_root).parts):
            continue
        if path.suffix.lower() in BINARY_EXTENSIONS:
            continue
        try:
            if path.stat().st_size > max_file_bytes:
                logger.debug("Skipping large file %s", path)
                continue
            raw = path.read_bytes()
        except OSError:
            logger.debug("Skipping unreadable file %s", path)
            continue
        if b"\x00" in raw:
            logger.debug("Skipping binary-like file %s", path)
            continue
        try:
            content = raw.decode("utf-8")
        except UnicodeDecodeError:
            logger.debug("Skipping non-UTF8 file %s", path)
            continue
        documents.append(SourceDocument(path=str(path.relative_to(repo_root)), content=content))
    return documents


def chunk_document(
    path: str,
    content: str,
    chunk_lines: int = 120,
    overlap: int = 30,
) -> list[Chunk]:
    if chunk_lines <= 0:
        raise ValueError("chunk_lines must be positive")
    if overlap < 0:
        raise ValueError("overlap must be non-negative")
    if overlap >= chunk_lines:
        raise ValueError("overlap must be smaller than chunk_lines")

    lines = content.splitlines()
    if not lines:
        return []

    file_sha = _sha256_text(content)
    step = chunk_lines - overlap
    chunks: list[Chunk] = []

    for start_index in range(0, len(lines), step):
        end_index = min(start_index + chunk_lines, len(lines))
        chunk_text = "\n".join(lines[start_index:end_index])
        chunk_start = start_index + 1
        chunk_end = end_index
        chunk_sha = _sha256_text(f"{path}|{file_sha}|{chunk_start}|{chunk_end}|{chunk_text}")
        chunk_id = f"{path}:{chunk_start}-{chunk_end}:{chunk_sha[:12]}"
        chunks.append(
            Chunk(
                chunk_id=chunk_id,
                path=path,
                text=chunk_text,
                chunk_start=chunk_start,
                chunk_end=chunk_end,
                file_sha=file_sha,
                chunk_sha=chunk_sha,
            )
        )
        if end_index == len(lines):
            break
    return chunks


def chunk_repository(
    repo_root: Path,
    exclude_dirs: Iterable[str],
    max_file_bytes: int,
    chunk_lines: int,
    overlap: int,
) -> list[Chunk]:
    chunks: list[Chunk] = []
    for document in discover_source_documents(repo_root, exclude_dirs, max_file_bytes):
        chunks.extend(chunk_document(document.path, document.content, chunk_lines=chunk_lines, overlap=overlap))
    logger.info("Chunked %s repository chunks", len(chunks))
    return chunks
