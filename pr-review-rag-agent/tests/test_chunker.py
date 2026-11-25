from __future__ import annotations

from review_agent.chunker import chunk_document


def test_chunk_document_applies_overlap() -> None:
    content = "\n".join(f"line {index}" for index in range(1, 11))
    chunks = chunk_document("src/example.py", content, chunk_lines=4, overlap=1)

    assert [(chunk.chunk_start, chunk.chunk_end) for chunk in chunks] == [(1, 4), (4, 7), (7, 10)]
    assert chunks[0].text.splitlines()[0] == "line 1"
    assert chunks[1].text.splitlines()[0] == "line 4"
    assert chunks[0].file_sha == chunks[-1].file_sha
