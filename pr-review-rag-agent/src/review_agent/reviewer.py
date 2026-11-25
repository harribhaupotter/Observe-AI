from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

import httpx

from review_agent.config import ProviderConfig
from review_agent.diff_parser import ChangedFile, ParsedDiff
from review_agent.github_client import PullRequest
from review_agent.retrieval import ContextRetriever, HunkContext

logger = logging.getLogger(__name__)

SEVERITIES = {"low", "medium", "high", "critical"}
FINDINGS_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "file": {"type": "string"},
                    "line": {"type": "integer"},
                    "severity": {"type": "string", "enum": sorted(SEVERITIES)},
                    "title": {"type": "string"},
                    "body": {"type": "string"},
                    "suggested_patch": {"type": "string"},
                },
                "required": ["file", "line", "severity", "title", "body"],
            },
        }
    },
    "required": ["findings"],
}
SYSTEM_PROMPT = """You are an expert pull request reviewer.
Focus on high-signal findings only:
- correctness bugs
- security issues
- performance regressions
- reliability risks
Avoid style-only or naming-only nitpicks unless they indicate a severe defect.
Return JSON only, with this exact shape:
{
  "findings": [
    {
      "file": "path/to/file.py",
      "line": 123,
      "severity": "medium",
      "title": "short title",
      "body": "concise actionable explanation",
      "suggested_patch": "optional patch snippet"
    }
  ]
}
Rules:
- Only report findings for the changed file currently under review.
- Only report findings on changed lines explicitly listed as valid target lines.
- Keep comments concise, actionable, and specific.
- If there are no high-signal findings, return {"findings":[]}.
"""


class LLMReviewError(RuntimeError):
    """Raised when the chat model call fails or returns invalid data."""


@dataclass(slots=True)
class ReviewFinding:
    file: str
    line: int
    severity: str
    title: str
    body: str
    suggested_patch: str | None = None

    @property
    def fingerprint(self) -> str:
        payload = f"{self.file}|{self.line}|{self.title.strip().lower()}"
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


@dataclass(slots=True)
class InvalidFinding:
    finding: ReviewFinding
    reason: str


@dataclass(slots=True)
class ReviewResult:
    valid_findings: list[ReviewFinding]
    invalid_findings: list[InvalidFinding]
    reviewed_hunks: int


def extract_json_payload(content: str) -> dict[str, Any]:
    fenced_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", content, re.DOTALL)
    candidate = fenced_match.group(1) if fenced_match is not None else content.strip()
    if fenced_match is None:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise LLMReviewError("Model response did not contain a JSON object")
        candidate = candidate[start : end + 1]
    try:
        payload = json.loads(candidate)
    except json.JSONDecodeError as exc:
        raise LLMReviewError(f"Model response contained invalid JSON: {exc}") from exc
    if not isinstance(payload, dict):
        raise LLMReviewError("Model response root must be a JSON object")
    return payload


def parse_finding_payload(payload: Any) -> ReviewFinding:
    if not isinstance(payload, dict):
        raise LLMReviewError("Finding payload must be an object")
    file_path = payload.get("file")
    line = payload.get("line")
    severity = payload.get("severity")
    title = payload.get("title")
    body = payload.get("body")
    suggested_patch = payload.get("suggested_patch")

    if not isinstance(file_path, str) or not file_path.strip():
        raise LLMReviewError("Finding file must be a non-empty string")
    if not isinstance(line, int) or line <= 0:
        raise LLMReviewError("Finding line must be a positive integer")
    if not isinstance(severity, str) or severity.lower() not in SEVERITIES:
        raise LLMReviewError("Finding severity must be one of low, medium, high, critical")
    if not isinstance(title, str) or not title.strip():
        raise LLMReviewError("Finding title must be a non-empty string")
    if not isinstance(body, str) or not body.strip():
        raise LLMReviewError("Finding body must be a non-empty string")
    if suggested_patch is not None and not isinstance(suggested_patch, str):
        raise LLMReviewError("Finding suggested_patch must be a string when provided")

    return ReviewFinding(
        file=file_path.strip(),
        line=line,
        severity=severity.lower(),
        title=title.strip(),
        body=body.strip(),
        suggested_patch=(
            suggested_patch.strip() if isinstance(suggested_patch, str) and suggested_patch.strip() else None
        ),
    )


def validate_findings_for_file(
    findings: Iterable[ReviewFinding],
    changed_file: ChangedFile,
) -> tuple[list[ReviewFinding], list[InvalidFinding]]:
    valid: list[ReviewFinding] = []
    invalid: list[InvalidFinding] = []
    for finding in findings:
        if finding.file != changed_file.path:
            invalid.append(
                InvalidFinding(
                    finding=finding,
                    reason=f"Model referenced {finding.file}, expected {changed_file.path}",
                )
            )
            continue
        if finding.line not in changed_file.valid_target_lines:
            invalid.append(
                InvalidFinding(
                    finding=finding,
                    reason=f"Line {finding.line} is not a valid changed target line",
                )
            )
            continue
        valid.append(finding)
    return valid, invalid


class PullRequestReviewer:
    def __init__(self, provider: ProviderConfig) -> None:
        self._provider = provider
        self._client = httpx.Client(timeout=provider.timeout_seconds)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> PullRequestReviewer:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def review(
        self,
        pr: PullRequest,
        diff: ParsedDiff,
        retriever: ContextRetriever,
    ) -> ReviewResult:
        valid_findings: list[ReviewFinding] = []
        invalid_findings: list[InvalidFinding] = []
        seen_fingerprints: set[str] = set()
        reviewed_hunks = 0

        for changed_file in diff.files:
            if not changed_file.valid_target_lines:
                logger.info(
                    "Skipping %s because it has no valid inline target lines",
                    changed_file.path,
                )
                continue
            for hunk in changed_file.hunks:
                if not hunk.valid_target_lines:
                    continue
                context = retriever.retrieve_for_hunk(pr.title, pr.body, changed_file, hunk)
                findings = self._review_hunk(pr, changed_file, context)
                reviewed_hunks += 1
                valid, invalid = validate_findings_for_file(findings, changed_file)
                for finding in valid:
                    if finding.fingerprint in seen_fingerprints:
                        continue
                    seen_fingerprints.add(finding.fingerprint)
                    valid_findings.append(finding)
                for invalid_finding in invalid:
                    if invalid_finding.finding.fingerprint in seen_fingerprints:
                        continue
                    seen_fingerprints.add(invalid_finding.finding.fingerprint)
                    invalid_findings.append(invalid_finding)

        return ReviewResult(
            valid_findings=valid_findings,
            invalid_findings=invalid_findings,
            reviewed_hunks=reviewed_hunks,
        )

    def _review_hunk(
        self,
        pr: PullRequest,
        changed_file: ChangedFile,
        context: HunkContext,
    ) -> list[ReviewFinding]:
        user_prompt = self._build_user_prompt(pr, changed_file, context)
        try:
            response = self._client.post(
                self._provider.generate_content_url,
                headers={
                    "x-goog-api-key": self._provider.api_key,
                    "Content-Type": "application/json",
                },
                json={
                    "system_instruction": {"parts": [{"text": SYSTEM_PROMPT}]},
                    "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                    "generationConfig": {
                        "temperature": 0.1,
                        "responseMimeType": "application/json",
                        "responseJsonSchema": FINDINGS_RESPONSE_SCHEMA,
                    },
                },
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise LLMReviewError(f"Chat completion request failed: {exc}") from exc

        payload = response.json()
        content = self._extract_response_content(payload)
        parsed = extract_json_payload(content)
        findings_payload = parsed.get("findings")
        if not isinstance(findings_payload, list):
            raise LLMReviewError("Model response JSON must contain a findings list")
        findings = [parse_finding_payload(item) for item in findings_payload]
        logger.info(
            "Model returned %s finding candidates for %s %s",
            len(findings),
            changed_file.path,
            context.hunk_header,
        )
        return findings

    def _extract_response_content(self, payload: Any) -> str:
        if not isinstance(payload, dict):
            raise LLMReviewError("Gemini response was not an object")
        candidates = payload.get("candidates")
        if not isinstance(candidates, list) or not candidates:
            prompt_feedback = payload.get("promptFeedback")
            if isinstance(prompt_feedback, dict):
                block_reason = prompt_feedback.get("blockReason")
                if isinstance(block_reason, str) and block_reason:
                    raise LLMReviewError(f"Gemini response was blocked: {block_reason}")
            raise LLMReviewError("Gemini response did not contain candidates")
        candidate = candidates[0]
        if not isinstance(candidate, dict):
            raise LLMReviewError("Gemini response candidate was not an object")
        content = candidate.get("content")
        if not isinstance(content, dict):
            raise LLMReviewError("Gemini response candidate did not contain content")
        parts = content.get("parts")
        if not isinstance(parts, list) or not parts:
            raise LLMReviewError("Gemini response candidate content was empty")
        text_parts: list[str] = []
        for item in parts:
            if isinstance(item, dict) and isinstance(item.get("text"), str):
                text_parts.append(item["text"])
        if text_parts:
            return "\n".join(text_parts)
        raise LLMReviewError("Gemini response candidate did not contain text parts")

    def _build_user_prompt(
        self,
        pr: PullRequest,
        changed_file: ChangedFile,
        context: HunkContext,
    ) -> str:
        valid_lines = ", ".join(str(line) for line in sorted(changed_file.valid_target_lines))
        retrieved_context = "\n\n".join(
            (
                "Context file: "
                f"{result.chunk.path}:{result.chunk.chunk_start}-{result.chunk.chunk_end}\n"
                f"Similarity: {result.score:.3f}\n"
                f"{result.chunk.text}"
            )
            for result in context.results
        )
        return (
            f"PR URL: {pr.html_url or '(unknown)'}\n"
            f"PR title: {pr.title or '(none)'}\n"
            f"PR body: {pr.body or '(none)'}\n"
            f"Changed file: {changed_file.path}\n"
            f"Valid changed target lines: {valid_lines}\n"
            "Review only the changed file and only the listed valid lines.\n\n"
            f"Hunk query:\n{context.query}\n\n"
            f"Retrieved repository context:\n{retrieved_context or '(none)'}\n"
        )
