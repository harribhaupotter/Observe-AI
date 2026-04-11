from __future__ import annotations

import sys
from pathlib import Path
from typing import Any


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _ensure_review_agent_path() -> None:
    package_root = _repo_root() / "pr-review-rag-agent" / "src"
    if str(package_root) not in sys.path:
        sys.path.insert(0, str(package_root))


def _load_review_modules() -> dict[str, Any]:
    _ensure_review_agent_path()
    from review_agent.cli import build_index
    from review_agent.config import load_config, require_github_token
    from review_agent.diff_parser import FilePatchMetadata, parse_pr_diff
    from review_agent.embeddings import GeminiEmbeddingClient
    from review_agent.github_client import GitHubClient
    from review_agent.retrieval import ContextRetriever
    from review_agent.reviewer import PullRequestReviewer
    from review_agent.vector_store import FaissVectorStore

    return {
        "build_index": build_index,
        "load_config": load_config,
        "require_github_token": require_github_token,
        "FilePatchMetadata": FilePatchMetadata,
        "parse_pr_diff": parse_pr_diff,
        "GeminiEmbeddingClient": GeminiEmbeddingClient,
        "GitHubClient": GitHubClient,
        "ContextRetriever": ContextRetriever,
        "PullRequestReviewer": PullRequestReviewer,
        "FaissVectorStore": FaissVectorStore,
    }


def search_repo_context(query: str, repo_root: str | None = None, top_k: int = 5) -> dict[str, Any]:
    modules = _load_review_modules()
    load_config = modules["load_config"]
    build_index = modules["build_index"]
    GeminiEmbeddingClient = modules["GeminiEmbeddingClient"]
    FaissVectorStore = modules["FaissVectorStore"]

    config = load_config(repo_root=repo_root or _repo_root())
    store = FaissVectorStore.load(config.index_dir)
    index_built = False
    if store is None:
        store, _ = build_index(config)
        index_built = True

    with GeminiEmbeddingClient(config.provider) as embedder:
        vectors = embedder.embed_texts([query], task_type="RETRIEVAL_QUERY")
    if not vectors:
        return {"query": query, "repo_root": str(config.repo_root), "results": []}

    results = store.search(vectors[0], top_k)
    return {
        "query": query,
        "repo_root": str(config.repo_root),
        "index_dir": str(config.index_dir),
        "index_built": index_built,
        "results": [
            {
                "path": result.chunk.path,
                "chunk_id": result.chunk.chunk_id,
                "score": result.score,
                "start_line": result.chunk.chunk_start,
                "end_line": result.chunk.chunk_end,
                "snippet": result.chunk.text,
            }
            for result in results
        ],
    }


def review_pr(
    repo_owner: str,
    repo_name: str,
    pr_number: int,
    repo_root: str | None = None,
) -> dict[str, Any]:
    modules = _load_review_modules()
    load_config = modules["load_config"]
    require_github_token = modules["require_github_token"]
    build_index = modules["build_index"]
    GitHubClient = modules["GitHubClient"]
    FilePatchMetadata = modules["FilePatchMetadata"]
    parse_pr_diff = modules["parse_pr_diff"]
    GeminiEmbeddingClient = modules["GeminiEmbeddingClient"]
    ContextRetriever = modules["ContextRetriever"]
    PullRequestReviewer = modules["PullRequestReviewer"]

    config = load_config(repo_root=repo_root or _repo_root())
    github_token = require_github_token(config)

    with GitHubClient(github_token, timeout_seconds=config.provider.timeout_seconds) as github:
        pull_request = github.get_pull_request(repo_owner, repo_name, pr_number)
        pr_files = github.list_pull_request_files(repo_owner, repo_name, pr_number)
        diff_text = github.get_pull_request_diff(repo_owner, repo_name, pr_number)

    parsed_diff = parse_pr_diff(
        diff_text,
        file_metadata=[
            FilePatchMetadata(
                filename=item.filename,
                status=item.status,
                additions=item.additions,
                deletions=item.deletions,
            )
            for item in pr_files
        ],
    )

    store, stats = build_index(config)
    with (
        GeminiEmbeddingClient(config.provider) as embedder,
        PullRequestReviewer(config.provider) as reviewer,
    ):
        retriever = ContextRetriever(store, embedder, config.retrieve_k)
        review_result = reviewer.review(pull_request, parsed_diff, retriever)

    return {
        "repo_owner": repo_owner,
        "repo_name": repo_name,
        "pr_number": pr_number,
        "summary": {
            "reviewed_hunks": review_result.reviewed_hunks,
            "valid_findings": len(review_result.valid_findings),
            "invalid_findings": len(review_result.invalid_findings),
            "indexed_chunks": stats.total_chunks,
        },
        "pull_request": {
            "title": pull_request.title,
            "body": pull_request.body,
            "html_url": pull_request.html_url,
            "head_sha": pull_request.head_sha,
            "base_sha": pull_request.base_sha,
        },
        "findings": [
            {
                "file": finding.file,
                "line": finding.line,
                "severity": finding.severity,
                "title": finding.title,
                "body": finding.body,
                "suggested_patch": finding.suggested_patch,
            }
            for finding in review_result.valid_findings
        ],
        "invalid_findings": [
            {
                "file": invalid.finding.file,
                "line": invalid.finding.line,
                "severity": invalid.finding.severity,
                "title": invalid.finding.title,
                "reason": invalid.reason,
            }
            for invalid in review_result.invalid_findings
        ],
    }
