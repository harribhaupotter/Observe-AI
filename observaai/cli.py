"""Command-line entry point used by the GitHub Actions workflows."""

from __future__ import annotations

import argparse
import os
import sys

from .artifacts import build_artifact_bundle
from .commands import (
    build_command_response,
    detect_comment_commands,
    should_ignore_comment,
)
from .config import (
    DEFAULT_METRIC_PREFIX,
    load_event,
    read_int_env,
    resolve_observaai_mode,
)
from .github import post_issue_comment, post_pr_review
from .grafana import ProvisioningResult
from .pipeline import analyze_pr_observability
from .provisioning import provision_grafana_resources
from .review import build_inline_comments, build_review_summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--pr", required=False, type=int)
    parser.add_argument("--event", required=False)
    parser.add_argument("--comment-body", required=False)
    parser.add_argument("--post-comment", action="store_true")
    parser.add_argument("--mode", choices=("pr-review", "comment-command"), default="pr-review")
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN")

    event = load_event(args.event)
    pr_number = args.pr
    if pr_number is None:
        pr_number = int(event.get("issue", {}).get("number", 0) or 0)
    if pr_number <= 0:
        print("A pull request number is required", file=sys.stderr)
        sys.exit(1)

    if args.mode == "comment-command":
        has_pr_event = bool(event.get("issue", {}).get("pull_request"))
        if not has_pr_event and not args.comment_body:
            print(
                "Comment-command mode requires a PR issue_comment event or --comment-body for CLI usage.",
                file=sys.stderr,
            )
            sys.exit(1)
        if has_pr_event and should_ignore_comment(event) and not args.comment_body:
            sys.exit(0)

        comment_body = args.comment_body or str((event.get("comment") or {}).get("body", ""))
        commands = detect_comment_commands(comment_body)
        if not (commands.get("dashboards") or commands.get("alerts") or commands.get("plan")):
            print("No supported ObservaAI command found in comment body.", file=sys.stderr)
            sys.exit(1)
        _, _, dashboards, alerts = analyze_pr_observability(args.repo, pr_number)
        metric_prefix = os.environ.get("OBSERVA_DEFAULT_METRIC_PREFIX", "").strip() or DEFAULT_METRIC_PREFIX
        provisioning = ProvisioningResult(
            mode="plan"
            if commands.get("plan") and not (commands.get("dashboards") or commands.get("alerts"))
            else "suggestion",
            requested_mode=str(commands.get("requested_mode", "") or ""),
        )
        if commands.get("dashboards") or commands.get("alerts"):
            try:
                provisioning = provision_grafana_resources(
                    pr_number,
                    os.environ.get("OBSERVA_SERVICE_NAME", ""),
                    commands,
                    dashboards,
                    alerts,
                )
            except Exception as e:
                provisioning = build_artifact_bundle(
                    pr_number,
                    os.environ.get("OBSERVA_SERVICE_NAME", ""),
                    commands,
                    dashboards,
                    alerts,
                    resolve_observaai_mode(str(commands.get("requested_mode", "") or "")),
                )
                provisioning.provisioning_error = str(e)
                provisioning.notes.append("ObservaAI fell back to artifact mode after Grafana provisioning failed.")
        response = build_command_response(
            pr_number,
            commands,
            dashboards,
            alerts,
            provisioning=provisioning,
            metric_prefix=metric_prefix,
        )
        should_post_comment = (has_pr_event and not args.comment_body) or args.post_comment
        if should_post_comment:
            if not token:
                print("GITHUB_TOKEN is required to post a PR comment.", file=sys.stderr)
                sys.exit(1)
            post_issue_comment(args.repo, pr_number, token, response)
        else:
            print(response)
        sys.exit(0)

    is_fork = bool(event.get("pull_request", {}).get("head", {}).get("repo", {}).get("fork"))

    if is_fork:
        msg = "ObservaAI: Skipping AI analysis for forked PRs to avoid secret exposure."
        try:
            if not token:
                raise RuntimeError("GITHUB_TOKEN is required to post a PR comment.")
            post_issue_comment(args.repo, pr_number, token, msg)
        except Exception as e:
            print(f"Fork PR: unable to comment (continuing): {e}", file=sys.stderr)
        sys.exit(0)

    files, gaps, dashboards, alerts = analyze_pr_observability(args.repo, pr_number)

    max_inline = read_int_env("OBSERVA_MAX_INLINE_COMMENTS", 10)
    inline_comments = build_inline_comments(gaps, files, max_inline)
    summary = build_review_summary(gaps, dashboards, alerts)

    try:
        if not token:
            raise RuntimeError("GITHUB_TOKEN is required to post a PR review.")
        post_pr_review(args.repo, pr_number, token, summary, inline_comments)
    except Exception as e:
        print(f"Failed to post PR review: {e}", file=sys.stderr)
        # Fallback: try issue comment with summary only
        try:
            if not token:
                raise RuntimeError("GITHUB_TOKEN is required to post a PR comment.")
            post_issue_comment(args.repo, pr_number, token, summary)
        except Exception as e2:
            print(f"Failed to post issue comment: {e2}", file=sys.stderr)
            sys.exit(1)
