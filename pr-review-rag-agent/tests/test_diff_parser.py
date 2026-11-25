from __future__ import annotations

from pathlib import Path

from review_agent.diff_parser import FilePatchMetadata, parse_pr_diff

FIXTURE_PATH = Path(__file__).parent / "fixtures" / "sample_pr.diff"


def test_parse_pr_diff_tracks_valid_changed_lines() -> None:
    parsed = parse_pr_diff(
        FIXTURE_PATH.read_text(encoding="utf-8"),
        file_metadata=[
            FilePatchMetadata(filename="src/service.py", status="modified", additions=3, deletions=1),
            FilePatchMetadata(filename="src/new_module.py", status="added", additions=3, deletions=0),
        ],
    )

    file_map = parsed.file_map()
    assert set(file_map) == {"src/service.py", "src/new_module.py"}

    service_file = file_map["src/service.py"]
    assert service_file.valid_target_lines == {2, 3, 4}
    assert service_file.hunks[0].changed_line_numbers() == [2, 3, 4]

    new_file = file_map["src/new_module.py"]
    assert new_file.status == "added"
    assert new_file.valid_target_lines == {1, 2, 3}
