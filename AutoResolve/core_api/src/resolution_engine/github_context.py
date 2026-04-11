from typing import Any


async def _gather_github_context(self, alert: PagerAlert) -> dict[str, Any]:
    """Gather GitHub-specific context for the alert."""
    github = mcp_integrations.get("github")
    if not github:
        return {}

    context = {}

    try:
        # Get repository for the service
        github_integration = github
        if hasattr(github_integration, 'get_repository_for_service'):
            repository = github_integration.get_repository_for_service(alert.service_name)
        else:
            # Fallback to metadata or service name
            repository = alert.metadata.get("repository", f"myorg/{alert.service_name}")

        if repository:
            logger.info(f"Gathering GitHub context for repository: {repository}")

            # Fetch recent commits
            commits_data = await github.fetch_context("recent_commits", repository=repository, since_hours=24)
            context["recent_commits"] = commits_data

            # Fetch open issues with incident label
            issues_data = await github.fetch_context("open_issues", repository=repository, labels=["incident", "bug"])
            context["open_issues"] = issues_data

            # Fetch GitHub Actions status
            actions_data = await github.fetch_context("github_actions_status", repository=repository)
            context["actions_status"] = actions_data

            # Fetch recent pull requests
            prs_data = await github.fetch_context("pull_requests", repository=repository, state="merged")
            context["recent_pull_requests"] = prs_data

            # Add repository info to context
            context["repository"] = repository

            # If high severity, prepare to create an issue
            if alert.severity in ["critical", "high"]:
                context["will_create_issue"] = True

    except Exception as e:
        logger.error(f"Error gathering GitHub context: {e}")
        context["error"] = str(e)

    return context

