from __future__ import annotations

import logging
from dataclasses import dataclass

from review_agent.github_client import GitHubClient, GitHubClientError, PullRequest
from review_agent.reviewer import InvalidFinding, ReviewFinding, ReviewResult

logger = logging.getLogger(__name__)

SUMMARY_MARKER = "<!-- review-agent:summary -->"
FINGERPRINT_PREFIX = "<!-- review-agent:fingerprint="


@dataclass(slots=True)
class PostingResult:
    inline_posted: int
    inline_skipped: int
    summary_comment_id: int | None


def extract_fingerprints(body: str) -> set[str]:
    fingerprints: set[str] = set()
    for line in body.splitlines():
        if line.startswith(FINGERPRINT_PREFIX) and line.endswith(" -->"):
            fingerprints.add(line[len(FINGERPRINT_PREFIX) : -4])
    return fingerprints


def render_inline_comment(finding: ReviewFinding) -> str:
    parts = [
        f"**{finding.severity.upper()}** {finding.title}",
        "",
        finding.body,
    ]
    if finding.suggested_patch:
        parts.extend(["", "Suggested patch:", "```diff", finding.suggested_patch, "```"])
    parts.extend(["", f"{FINGERPRINT_PREFIX}{finding.fingerprint} -->"])
    return "\n".join(parts)


def render_summary_comment(
    pr: PullRequest,
    review_result: ReviewResult | None,
    posting_result: PostingResult | None,
    summary_only_findings: list[InvalidFinding],
    *,
    failure_reason: str | None = None,
) -> str:
    lines = [SUMMARY_MARKER, "## PR Review Agent", ""]
    if failure_reason:
        lines.extend(
            [
                f"Review failed for PR #{pr.number}.",
                "",
                f"Failure reason: `{failure_reason}`",
            ]
        )
        return "\n".join(lines)

    if review_result is None or posting_result is None:
        raise ValueError("review_result and posting_result are required when failure_reason is not set")

    lines.extend(
        [
            f"Reviewed hunks: {review_result.reviewed_hunks}",
            f"Valid findings: {len(review_result.valid_findings)}",
            f"Summary-only findings: {len(summary_only_findings)}",
            f"Inline comments posted this run: {posting_result.inline_posted}",
            f"Inline comments skipped as duplicates: {posting_result.inline_skipped}",
            "",
        ]
    )

    if review_result.valid_findings:
        lines.append("### Findings")
        for finding in review_result.valid_findings:
            lines.append(f"- [{finding.severity}] `{finding.file}:{finding.line}` {finding.title}")
        lines.append("")
    else:
        lines.extend(["No high-signal findings were produced for the changed lines.", ""])

    if summary_only_findings:
        lines.append("### Summary Only")
        for invalid in summary_only_findings:
            lines.append(
                f"- [{invalid.finding.severity}] "
                f"`{invalid.finding.file}:{invalid.finding.line}` {invalid.finding.title}"
            )
            lines.append(f"  Reason: {invalid.reason}")
            lines.append(f"  {invalid.finding.body}")
        lines.append("")

    lines.append(f"Source PR: {pr.html_url or '(unknown)'}")
    return "\n".join(lines)


class CommentPoster:
    def __init__(self, github: GitHubClient) -> None:
        self._github = github

    def post_review(
        self,
        owner: str,
        repo: str,
        pr: PullRequest,
        review_result: ReviewResult,
    ) -> PostingResult:
        existing_review_comments = self._github.list_review_comments(owner, repo, pr.number)
        existing_fingerprints: set[str] = set()
        for comment in existing_review_comments:
            existing_fingerprints.update(extract_fingerprints(comment.body))

        inline_posted = 0
        inline_skipped = 0
        summary_only_findings = list(review_result.invalid_findings)

        for finding in review_result.valid_findings:
            if finding.fingerprint in existing_fingerprints:
                inline_skipped += 1
                continue
            try:
                self._github.post_review_comment(
                    owner,
                    repo,
                    pr.number,
                    body=render_inline_comment(finding),
                    commit_id=pr.head_sha,
                    path=finding.file,
                    line=finding.line,
                )
                existing_fingerprints.add(finding.fingerprint)
                inline_posted += 1
            except GitHubClientError as exc:
                logger.warning(
                    "Unable to post inline comment for %s:%s: %s",
                    finding.file,
                    finding.line,
                    exc,
                )
                summary_only_findings.append(
                    InvalidFinding(finding=finding, reason=f"GitHub rejected inline comment: {exc}")
                )

        summary_comment_id = self._upsert_summary_comment(
            owner,
            repo,
            pr,
            review_result,
            PostingResult(
                inline_posted=inline_posted,
                inline_skipped=inline_skipped,
                summary_comment_id=None,
            ),
            summary_only_findings,
        )
        return PostingResult(
            inline_posted=inline_posted,
            inline_skipped=inline_skipped,
            summary_comment_id=summary_comment_id,
        )

    def post_failure_summary(
        self,
        owner: str,
        repo: str,
        pr: PullRequest,
        failure_reason: str,
    ) -> int:
        return self._upsert_summary_comment(
            owner,
            repo,
            pr,
            review_result=None,
            posting_result=None,
            summary_only_findings=[],
            failure_reason=failure_reason,
        )

    def _upsert_summary_comment(
        self,
        owner: str,
        repo: str,
        pr: PullRequest,
        review_result: ReviewResult | None,
        posting_result: PostingResult | None,
        summary_only_findings: list[InvalidFinding],
        *,
        failure_reason: str | None = None,
    ) -> int:
        body = render_summary_comment(
            pr,
            review_result,
            posting_result,
            summary_only_findings,
            failure_reason=failure_reason,
        )
        existing_comments = self._github.list_issue_comments(owner, repo, pr.number)
        for comment in existing_comments:
            if SUMMARY_MARKER in comment.body:
                self._github.update_issue_comment(owner, repo, comment.comment_id, body)
                return comment.comment_id
        return self._github.post_issue_comment(owner, repo, pr.number, body)
