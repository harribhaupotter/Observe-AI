from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

HUNK_HEADER_RE = re.compile(
    r"^@@ -(?P<old_start>\d+)(?:,(?P<old_count>\d+))? \+(?P<new_start>\d+)(?:,(?P<new_count>\d+))? @@"
)


@dataclass(slots=True)
class DiffLine:
    kind: str
    text: str
    old_line: int | None
    new_line: int | None


@dataclass(slots=True)
class DiffHunk:
    header: str
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[DiffLine] = field(default_factory=list)
    valid_target_lines: set[int] = field(default_factory=set)

    def changed_line_numbers(self) -> list[int]:
        return sorted(self.valid_target_lines)

    def render(self) -> str:
        rendered_lines = [self.header]
        for line in self.lines:
            prefix = {"add": "+", "delete": "-", "context": " "}[line.kind]
            rendered_lines.append(f"{prefix}{line.text}")
        return "\n".join(rendered_lines)


@dataclass(slots=True)
class ChangedFile:
    path: str
    status: str = "modified"
    additions: int = 0
    deletions: int = 0
    hunks: list[DiffHunk] = field(default_factory=list)
    valid_target_lines: set[int] = field(default_factory=set)


@dataclass(slots=True)
class ParsedDiff:
    files: list[ChangedFile]

    def file_map(self) -> dict[str, ChangedFile]:
        return {changed_file.path: changed_file for changed_file in self.files}


@dataclass(slots=True)
class FilePatchMetadata:
    filename: str
    status: str = "modified"
    additions: int = 0
    deletions: int = 0


def _finalize_hunk(changed_file: ChangedFile, hunk: DiffHunk | None) -> None:
    if hunk is None:
        return
    changed_file.hunks.append(hunk)
    changed_file.valid_target_lines.update(hunk.valid_target_lines)


def parse_pr_diff(
    diff_text: str,
    file_metadata: Iterable[FilePatchMetadata] | None = None,
) -> ParsedDiff:
    metadata_by_path = {item.filename: item for item in file_metadata or []}
    files: list[ChangedFile] = []
    current_file: ChangedFile | None = None
    current_hunk: DiffHunk | None = None
    old_line_number = 0
    new_line_number = 0

    for raw_line in diff_text.splitlines():
        if raw_line.startswith("diff --git "):
            if current_file is not None:
                _finalize_hunk(current_file, current_hunk)
                files.append(current_file)
            current_file = None
            current_hunk = None
            continue

        if raw_line.startswith("+++ b/"):
            path = raw_line[6:]
            metadata = metadata_by_path.get(path)
            current_file = ChangedFile(
                path=path,
                status=metadata.status if metadata is not None else "modified",
                additions=metadata.additions if metadata is not None else 0,
                deletions=metadata.deletions if metadata is not None else 0,
            )
            current_hunk = None
            continue

        if raw_line.startswith("@@ "):
            if current_file is None:
                logger.debug("Ignoring hunk outside file: %s", raw_line)
                continue
            _finalize_hunk(current_file, current_hunk)
            match = HUNK_HEADER_RE.match(raw_line)
            if match is None:
                raise ValueError(f"Invalid hunk header: {raw_line}")
            old_line_number = int(match.group("old_start"))
            new_line_number = int(match.group("new_start"))
            current_hunk = DiffHunk(
                header=raw_line,
                old_start=old_line_number,
                old_count=int(match.group("old_count") or "1"),
                new_start=new_line_number,
                new_count=int(match.group("new_count") or "1"),
            )
            continue

        if current_hunk is None:
            continue

        if raw_line.startswith("+") and not raw_line.startswith("+++"):
            current_hunk.lines.append(DiffLine(kind="add", text=raw_line[1:], old_line=None, new_line=new_line_number))
            current_hunk.valid_target_lines.add(new_line_number)
            new_line_number += 1
            continue

        if raw_line.startswith("-") and not raw_line.startswith("---"):
            current_hunk.lines.append(
                DiffLine(kind="delete", text=raw_line[1:], old_line=old_line_number, new_line=None)
            )
            old_line_number += 1
            continue

        if raw_line.startswith("\\ No newline at end of file"):
            continue

        context_text = raw_line[1:] if raw_line.startswith(" ") else raw_line
        current_hunk.lines.append(
            DiffLine(
                kind="context",
                text=context_text,
                old_line=old_line_number,
                new_line=new_line_number,
            )
        )
        old_line_number += 1
        new_line_number += 1

    if current_file is not None:
        _finalize_hunk(current_file, current_hunk)
        files.append(current_file)

    for metadata in metadata_by_path.values():
        if metadata.filename not in {changed_file.path for changed_file in files}:
            files.append(
                ChangedFile(
                    path=metadata.filename,
                    status=metadata.status,
                    additions=metadata.additions,
                    deletions=metadata.deletions,
                )
            )

    return ParsedDiff(files=files)
