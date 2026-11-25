from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import httpx

logger = logging.getLogger(__name__)

GITHUB_API_URL = "https://api.github.com"


class GitHubClientError(RuntimeError):
    """Raised when a GitHub API request fails."""


@dataclass(slots=True)
class PullRequest:
    number: int
    title: str
    body: str
    head_sha: str
    base_sha: str
    html_url: str


@dataclass(slots=True)
class PullRequestFile:
    filename: str
    status: str
    additions: int
    deletions: int
    patch: str | None


@dataclass(slots=True)
class IssueComment:
    comment_id: int
    body: str


@dataclass(slots=True)
class ReviewComment:
    comment_id: int
    body: str
    path: str | None
    line: int | None


class GitHubClient:
    def __init__(self, token: str, timeout_seconds: float = 30.0) -> None:
        self._client = httpx.Client(
            base_url=GITHUB_API_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
            timeout=timeout_seconds,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> GitHubClient:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        try:
            response = self._client.request(
                method,
                path,
                params=params,
                json=json_body,
                headers=headers,
            )
            response.raise_for_status()
            return response
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text.strip()
            raise GitHubClientError(f"GitHub API request failed with {exc.response.status_code}: {detail}") from exc
        except httpx.HTTPError as exc:
            raise GitHubClientError(f"GitHub API request failed: {exc}") from exc

    def _paginate(self, path: str, *, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        merged_params = {"per_page": 100}
        if params is not None:
            merged_params.update(params)
        page = 1
        items: list[dict[str, Any]] = []
        while True:
            response = self._request("GET", path, params=merged_params | {"page": page})
            payload = response.json()
            if not isinstance(payload, list):
                raise GitHubClientError(f"Expected list response from GitHub for {path}")
            if not payload:
                break
            items.extend(item for item in payload if isinstance(item, dict))
            if len(payload) < merged_params["per_page"]:
                break
            page += 1
        return items

    def get_pull_request(self, owner: str, repo: str, pr_number: int) -> PullRequest:
        payload = self._request("GET", f"/repos/{owner}/{repo}/pulls/{pr_number}").json()
        if not isinstance(payload, dict):
            raise GitHubClientError("Unexpected pull request response payload")
        head = payload.get("head")
        base = payload.get("base")
        if not isinstance(head, dict) or not isinstance(base, dict):
            raise GitHubClientError("Pull request payload did not include head/base information")
        return PullRequest(
            number=int(payload["number"]),
            title=str(payload.get("title") or ""),
            body=str(payload.get("body") or ""),
            head_sha=str(head.get("sha") or ""),
            base_sha=str(base.get("sha") or ""),
            html_url=str(payload.get("html_url") or ""),
        )

    def list_pull_request_files(self, owner: str, repo: str, pr_number: int) -> list[PullRequestFile]:
        payload = self._paginate(f"/repos/{owner}/{repo}/pulls/{pr_number}/files")
        files: list[PullRequestFile] = []
        for item in payload:
            files.append(
                PullRequestFile(
                    filename=str(item.get("filename") or ""),
                    status=str(item.get("status") or "modified"),
                    additions=int(item.get("additions") or 0),
                    deletions=int(item.get("deletions") or 0),
                    patch=str(item["patch"]) if item.get("patch") is not None else None,
                )
            )
        return files

    def get_pull_request_diff(self, owner: str, repo: str, pr_number: int) -> str:
        response = self._request(
            "GET",
            f"/repos/{owner}/{repo}/pulls/{pr_number}",
            headers={"Accept": "application/vnd.github.v3.diff"},
        )
        return response.text

    def list_issue_comments(self, owner: str, repo: str, issue_number: int) -> list[IssueComment]:
        payload = self._paginate(f"/repos/{owner}/{repo}/issues/{issue_number}/comments")
        return [IssueComment(comment_id=int(item["id"]), body=str(item.get("body") or "")) for item in payload]

    def list_review_comments(self, owner: str, repo: str, pr_number: int) -> list[ReviewComment]:
        payload = self._paginate(f"/repos/{owner}/{repo}/pulls/{pr_number}/comments")
        comments: list[ReviewComment] = []
        for item in payload:
            comments.append(
                ReviewComment(
                    comment_id=int(item["id"]),
                    body=str(item.get("body") or ""),
                    path=str(item["path"]) if item.get("path") is not None else None,
                    line=int(item["line"]) if item.get("line") is not None else None,
                )
            )
        return comments

    def post_issue_comment(self, owner: str, repo: str, issue_number: int, body: str) -> int:
        payload = self._request(
            "POST",
            f"/repos/{owner}/{repo}/issues/{issue_number}/comments",
            json_body={"body": body},
        ).json()
        if not isinstance(payload, dict) or "id" not in payload:
            raise GitHubClientError("Issue comment response did not include an id")
        return int(payload["id"])

    def update_issue_comment(self, owner: str, repo: str, comment_id: int, body: str) -> None:
        self._request(
            "PATCH",
            f"/repos/{owner}/{repo}/issues/comments/{comment_id}",
            json_body={"body": body},
        )

    def post_review_comment(
        self,
        owner: str,
        repo: str,
        pr_number: int,
        *,
        body: str,
        commit_id: str,
        path: str,
        line: int,
    ) -> int:
        payload = self._request(
            "POST",
            f"/repos/{owner}/{repo}/pulls/{pr_number}/comments",
            json_body={
                "body": body,
                "commit_id": commit_id,
                "path": path,
                "line": line,
                "side": "RIGHT",
            },
        ).json()
        if not isinstance(payload, dict) or "id" not in payload:
            raise GitHubClientError("Review comment response did not include an id")
        return int(payload["id"])
