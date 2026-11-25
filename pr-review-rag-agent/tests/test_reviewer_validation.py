from __future__ import annotations

import pytest

from review_agent.config import ProviderConfig
from review_agent.diff_parser import ChangedFile
from review_agent.reviewer import (
    LLMReviewError,
    PullRequestReviewer,
    ReviewFinding,
    extract_json_payload,
    parse_finding_payload,
    validate_findings_for_file,
)


def test_extract_json_payload_accepts_fenced_json() -> None:
    payload = extract_json_payload(
        "Model output:\n```json\n"
        '{"findings":[{"file":"src/service.py","line":2,"severity":"high",'
        '"title":"Null dereference","body":"Guard the None path."}]}\n'
        "```"
    )

    assert payload["findings"][0]["line"] == 2


def test_parse_finding_payload_rejects_invalid_severity() -> None:
    with pytest.raises(LLMReviewError):
        parse_finding_payload(
            {
                "file": "src/service.py",
                "line": 2,
                "severity": "info",
                "title": "Bad severity",
                "body": "Not allowed",
            }
        )


def test_validate_findings_for_file_splits_invalid_lines() -> None:
    changed_file = ChangedFile(path="src/service.py", valid_target_lines={2, 3})
    findings = [
        ReviewFinding(
            file="src/service.py",
            line=2,
            severity="medium",
            title="Valid",
            body="This line is allowed.",
        ),
        ReviewFinding(
            file="src/service.py",
            line=9,
            severity="high",
            title="Invalid line",
            body="This line is outside the diff.",
        ),
    ]

    valid, invalid = validate_findings_for_file(findings, changed_file)

    assert [item.title for item in valid] == ["Valid"]
    assert invalid[0].reason == "Line 9 is not a valid changed target line"


def test_extract_response_content_accepts_gemini_candidates() -> None:
    reviewer = PullRequestReviewer(ProviderConfig(api_key="test-key"))
    try:
        content = reviewer._extract_response_content(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": '{"findings":[{"file":"src/service.py","line":2,"severity":"high",'
                                    '"title":"Null dereference","body":"Guard the None path."}]}'
                                }
                            ]
                        }
                    }
                ]
            }
        )
    finally:
        reviewer.close()

    assert '"severity":"high"' in content
