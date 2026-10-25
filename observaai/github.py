"""GitHub access: PR diffs and metadata, reviews and comments (REST API with gh CLI fallback)."""

from __future__ import annotations

import shutil
import subprocess

import requests

GITHUB_API = "https://api.github.com"


def gh_request(method: str, url: str, token: str | None, headers: dict | None = None, **kwargs):
    h = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        h["Authorization"] = f"token {token}"
    if headers:
        h.update(headers)
    resp = requests.request(method, url, headers=h, **kwargs)
    return resp


def fetch_pr_diff_with_gh(repo: str, pr_number: int) -> str:
    if not shutil.which("gh"):
        raise RuntimeError("GitHub CLI is not installed")

    result = subprocess.run(
        ["gh", "pr", "diff", str(pr_number), "--repo", repo],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if result.returncode != 0:
        stderr = (result.stderr or "").strip()
        raise RuntimeError(f"`gh pr diff` failed: {stderr or f'exit {result.returncode}'}")
    if not result.stdout.strip():
        raise RuntimeError("`gh pr diff` returned an empty diff")
    return result.stdout


def fetch_pr_diff(repo: str, pr_number: int, token: str) -> str:
    url = f"{GITHUB_API}/repos/{repo}/pulls/{pr_number}"
    api_error = ""
    try:
        resp = gh_request("GET", url, token, headers={"Accept": "application/vnd.github.v3.diff"})
        if resp.status_code < 300:
            return resp.text
        api_error = f"Failed to fetch diff: {resp.status_code} {resp.text}"
    except requests.RequestException as exc:
        api_error = f"Failed to fetch diff: {exc}"

    try:
        return fetch_pr_diff_with_gh(repo, pr_number)
    except Exception as gh_exc:
        if api_error:
            raise RuntimeError(f"{api_error}; fallback via gh failed: {gh_exc}") from gh_exc
        raise


def fetch_pr_metadata(repo: str, pr_number: int, token: str) -> dict:
    url = f"{GITHUB_API}/repos/{repo}/pulls/{pr_number}"
    response = gh_request("GET", url, token)
    if response.status_code >= 300:
        raise RuntimeError(f"Failed to fetch PR metadata: {response.status_code} {response.text}")
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError("Unexpected PR metadata payload")
    return payload


def post_pr_review(repo: str, pr_number: int, token: str, body: str, comments: list[dict]):
    url = f"{GITHUB_API}/repos/{repo}/pulls/{pr_number}/reviews"
    payload = {
        "body": body,
        "event": "COMMENT",
        "comments": comments,
    }
    resp = gh_request("POST", url, token, json=payload)
    if resp.status_code >= 300:
        raise RuntimeError(f"Failed to post review: {resp.status_code} {resp.text}")


def post_issue_comment(repo: str, pr_number: int, token: str, body: str):
    url = f"{GITHUB_API}/repos/{repo}/issues/{pr_number}/comments"
    payload = {"body": body}
    resp = gh_request("POST", url, token, json=payload)
    if resp.status_code >= 300:
        raise RuntimeError(f"Failed to post comment: {resp.status_code} {resp.text}")
