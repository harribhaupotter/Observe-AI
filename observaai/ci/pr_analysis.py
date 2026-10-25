"""ObservaAI CI entry point.

Kept so ``python observaai/ci/pr_analysis.py ...`` (used by the GitHub Actions
workflows) keeps working. The implementation lives in the ``observaai`` package;
prefer ``python -m observaai`` and importing from the modules directly.
"""

import sys
from pathlib import Path

if __package__ in (None, ""):  # run as a script: make the repo root importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from observaai.artifacts import (  # noqa: E402,F401
    build_artifact_bundle,
    build_artifact_directory,
    write_json_artifact,
)
from observaai.cli import (  # noqa: E402,F401
    main,
)
from observaai.commands import (  # noqa: E402,F401
    build_command_response,
    detect_comment_commands,
    should_ignore_comment,
)
from observaai.config import (  # noqa: E402,F401
    ARTIFACT_DIRNAME,
    DEFAULT_ARTIFACT_DATASOURCE_NAME,
    DEFAULT_ARTIFACT_DATASOURCE_TYPE,
    DEFAULT_ARTIFACT_DATASOURCE_UID,
    DEFAULT_GEMINI_MODEL,
    DEFAULT_METRIC_PREFIX,
    DEFAULT_REFRESH,
    VALID_OBSERVAAI_MODES,
    GrafanaConnection,
    build_assumed_datasource,
    clamp_int,
    load_event,
    read_int_env,
    resolve_grafana_connection,
    resolve_observaai_mode,
    to_relative_path,
)
from observaai.diff import (  # noqa: E402,F401
    parse_diff,
)
from observaai.github import (  # noqa: E402,F401
    GITHUB_API,
    fetch_pr_diff,
    fetch_pr_diff_with_gh,
    fetch_pr_metadata,
    gh_request,
    post_issue_comment,
    post_pr_review,
)
from observaai.grafana import (  # noqa: E402,F401
    ProvisioningResult,
    build_alert_payload,
    build_alert_payloads,
    build_dashboard_payload,
    build_threshold_steps,
    grafana_create_dashboard,
    grafana_find_datasource,
    grafana_get_or_create_folder,
    grafana_get_org_id,
    grafana_list_alert_rules,
    grafana_request,
    grafana_upsert_alerts,
    slugify,
)
from observaai.heuristics import (  # noqa: E402,F401
    ERROR_KEYWORDS,
    LOG_KEYWORDS,
    METRIC_KEYWORDS,
    RISK_KEYWORDS,
    TRACE_KEYWORDS,
    contains_any,
    fallback_suggestions,
    heuristic_gaps,
    merge_results,
)
from observaai.llm import (  # noqa: E402,F401
    _generate_content,
    build_prompt,
    call_gemini,
    extract_json,
)
from observaai.pipeline import (  # noqa: E402,F401
    analyze_pr_observability,
)
from observaai.provisioning import (  # noqa: E402,F401
    provision_grafana_resources,
)
from observaai.review import (  # noqa: E402,F401
    build_inline_comments,
    build_review_summary,
)

if __name__ == "__main__":
    main()
