from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from review_agent.chunker import chunk_repository
from review_agent.comment_poster import CommentPoster
from review_agent.config import ConfigError, ReviewAgentConfig, load_config, require_github_token
from review_agent.diff_parser import FilePatchMetadata, parse_pr_diff
from review_agent.embeddings import EmbeddingError, GeminiEmbeddingClient
from review_agent.github_client import GitHubClient, GitHubClientError, PullRequest
from review_agent.retrieval import ContextRetriever
from review_agent.reviewer import LLMReviewError, PullRequestReviewer, ReviewResult
from review_agent.vector_store import FaissVectorStore, IndexBuildStats

logger = logging.getLogger(__name__)


def configure_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    )


def embedding_provider_signature(config: ReviewAgentConfig) -> str:
    return f"{config.provider.base_url}|{config.provider.embedding_model}"


def build_index(config: ReviewAgentConfig) -> tuple[FaissVectorStore, IndexBuildStats]:
    logger.info("Discovering repository files under %s", config.repo_root)
    chunks = chunk_repository(
        repo_root=config.repo_root,
        exclude_dirs=config.exclude_dirs,
        max_file_bytes=config.max_file_bytes,
        chunk_lines=config.chunk_lines,
        overlap=config.chunk_overlap,
    )
    store = FaissVectorStore(index_dir=config.index_dir)
    with GeminiEmbeddingClient(config.provider) as embedder:
        stats = store.build_or_update(
            chunks=chunks,
            embedder=embedder,
            provider_signature=embedding_provider_signature(config),
            batch_size=config.embedding_batch_size,
        )
    return store, stats


def run_index(args: argparse.Namespace) -> int:
    config = load_config(repo_root=args.repo_root)
    _, stats = build_index(config)
    logger.info(
        "Index build completed: total=%s reused=%s embedded=%s",
        stats.total_chunks,
        stats.reused_chunks,
        stats.embedded_chunks,
    )
    return 0


def run_review(args: argparse.Namespace) -> int:
    config = load_config(repo_root=args.repo_root)
    github_token = require_github_token(config)
    pull_request: PullRequest | None = None

    try:
        with GitHubClient(github_token, timeout_seconds=config.provider.timeout_seconds) as github:
            pull_request = github.get_pull_request(args.repo_owner, args.repo_name, args.pr_number)
            pr_files = github.list_pull_request_files(args.repo_owner, args.repo_name, args.pr_number)
            diff_text = github.get_pull_request_diff(args.repo_owner, args.repo_name, args.pr_number)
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
            logger.info("Parsed %s changed files from PR diff", len(parsed_diff.files))

            store, stats = build_index(config)
            logger.info(
                "Index ready: total=%s reused=%s embedded=%s",
                stats.total_chunks,
                stats.reused_chunks,
                stats.embedded_chunks,
            )

            with (
                GeminiEmbeddingClient(config.provider) as embedder,
                PullRequestReviewer(config.provider) as reviewer,
            ):
                retriever = ContextRetriever(store, embedder, config.retrieve_k)
                review_result = reviewer.review(pull_request, parsed_diff, retriever)

            logger.info(
                "Review completed: hunks=%s valid_findings=%s invalid_findings=%s",
                review_result.reviewed_hunks,
                len(review_result.valid_findings),
                len(review_result.invalid_findings),
            )

            if args.post_comments:
                poster = CommentPoster(github)
                posting_result = poster.post_review(
                    args.repo_owner,
                    args.repo_name,
                    pull_request,
                    review_result,
                )
                logger.info(
                    "Comments synced: inline_posted=%s inline_skipped=%s summary_comment_id=%s",
                    posting_result.inline_posted,
                    posting_result.inline_skipped,
                    posting_result.summary_comment_id,
                )
            else:
                _log_review_summary(review_result)
            return 0
    except (ConfigError, GitHubClientError, EmbeddingError, LLMReviewError, ValueError) as exc:
        logger.exception("Review failed")
        if args.post_comments and pull_request is not None:
            try:
                with GitHubClient(github_token, timeout_seconds=config.provider.timeout_seconds) as github:
                    CommentPoster(github).post_failure_summary(
                        args.repo_owner,
                        args.repo_name,
                        pull_request,
                        str(exc),
                    )
            except GitHubClientError:
                logger.exception("Unable to post failure summary comment")
        return 1


def _log_review_summary(review_result: ReviewResult) -> None:
    if not review_result.valid_findings and not review_result.invalid_findings:
        logger.info("No findings produced for reviewed hunks")
        return
    for finding in review_result.valid_findings:
        logger.info("VALID %s:%s [%s] %s", finding.file, finding.line, finding.severity, finding.title)
    for invalid in review_result.invalid_findings:
        logger.info(
            "SUMMARY_ONLY %s:%s [%s] %s (%s)",
            invalid.finding.file,
            invalid.finding.line,
            invalid.finding.severity,
            invalid.finding.title,
            invalid.reason,
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="review-agent", description="AI pull request review agent")
    parser.add_argument("--repo-root", default=Path.cwd(), type=Path, help="Local repository checkout path")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("index", help="Build or update the local embedding index")

    review_parser = subparsers.add_parser("review", help="Review a pull request and optionally post comments")
    review_parser.add_argument("--repo-owner", required=True, help="GitHub repository owner")
    review_parser.add_argument("--repo-name", required=True, help="GitHub repository name")
    review_parser.add_argument("--pr-number", required=True, type=int, help="Pull request number")
    review_parser.add_argument(
        "--post-comments",
        action="store_true",
        help="Post inline and summary GitHub PR comments",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(verbose=args.verbose)
    if args.command == "index":
        return run_index(args)
    if args.command == "review":
        return run_review(args)
    parser.error(f"Unsupported command: {args.command}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
