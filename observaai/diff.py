"""Unified diff parsing."""

from __future__ import annotations

import re


def parse_diff(diff_text: str) -> dict[str, dict]:
    files: dict[str, dict] = {}
    current_file = None
    new_line = 0
    in_hunk = False

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            current_file = None
            in_hunk = False
            continue
        if line.startswith("+++ b/"):
            current_file = line[6:]
            if current_file not in files:
                files[current_file] = {
                    "added_lines": [],
                    "added_line_numbers": set(),
                }
            continue
        if line.startswith("@@ "):
            in_hunk = True
            # @@ -a,b +c,d @@
            m = re.search(r"\+([0-9]+)(?:,([0-9]+))?", line)
            if m:
                new_line = int(m.group(1))
            else:
                new_line = 0
            continue
        if not in_hunk or current_file is None:
            continue

        if line.startswith("+") and not line.startswith("+++ "):
            content = line[1:]
            files[current_file]["added_lines"].append((new_line, content))
            files[current_file]["added_line_numbers"].add(new_line)
            new_line += 1
        elif line.startswith("-") and not line.startswith("--- "):
            # removed line, do not advance new_line
            continue
        else:
            new_line += 1

    return files
