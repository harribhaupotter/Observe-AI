# PR Review RAG Agent

`pr-review-rag-agent` is a headless CI-friendly code review bot for GitHub pull requests. It builds a local embedding index for the checked-out repository, retrieves repo context for each changed hunk, asks an LLM for structured findings, validates file and line mappings, and posts inline PR comments plus a rolling summary comment.

## Features

- `review-agent index` builds and reuses a local FAISS index for repository context.
- `review-agent review` fetches PR metadata, files, and diff from GitHub.
- Retrieval is hunk-aware and includes PR title/body, file path, and diff content.
- Review output is constrained to structured JSON findings.
- Only changed lines are eligible for inline GitHub review comments.
- Invalid or rejected inline findings fall back into a summary comment.
- Inline comments are deduplicated with a stable fingerprint marker.
- Failures attempt to post a summary comment before exiting non-zero.

## Architecture

1. `github_client.py` fetches PR metadata, changed files, diff text, and existing comments.
2. `diff_parser.py` turns the unified diff into files, hunks, and valid target lines.
3. `chunker.py` splits repository files into overlapping chunks with content hashes.
4. `embeddings.py` calls the Gemini embeddings API.
5. `vector_store.py` persists vectors and metadata in a local FAISS-backed cache.
6. `retrieval.py` builds hunk queries and returns top-k context chunks.
7. `reviewer.py` calls the chat model, validates JSON findings, and filters them to changed lines.
8. `comment_poster.py` posts inline review comments and upserts a summary issue comment.

## Project Layout

- `src/review_agent/config.py`
- `src/review_agent/github_client.py`
- `src/review_agent/diff_parser.py`
- `src/review_agent/chunker.py`
- `src/review_agent/embeddings.py`
- `src/review_agent/vector_store.py`
- `src/review_agent/retrieval.py`
- `src/review_agent/reviewer.py`
- `src/review_agent/comment_poster.py`
- `src/review_agent/cli.py`
- `tests/`
- `.env.example`

## Requirements

- Python 3.12 for CI.
- A GitHub token with pull request comment permissions.
- A Gemini API key with access to embeddings and content generation.

## Setup

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -e .[dev]
cp .env.example .env
```

Set these environment variables before running locally:

- `GITHUB_TOKEN`
- `GEMINI_API_KEY`
- `GEMINI_EMBEDDING_MODEL`
- `GEMINI_CHAT_MODEL`

Optional environment variables:

- `GEMINI_API_BASE` default: `https://generativelanguage.googleapis.com/v1beta`
- `REVIEW_AGENT_INDEX_DIR` default: `.review_agent/index`
- `REVIEW_AGENT_CHUNK_LINES` default: `120`
- `REVIEW_AGENT_CHUNK_OVERLAP` default: `30`
- `REVIEW_AGENT_TOP_K` default: `8`
- `REVIEW_AGENT_EMBEDDING_BATCH_SIZE` default: `24`
- `REVIEW_AGENT_MAX_FILE_BYTES` default: `256000`
- `LLM_TIMEOUT_SECONDS` default: `60`

## Using From A Larger Repo Root

If `pr-review-rag-agent/` lives inside a larger repository, keep the package in this subdirectory and use the
root workflow at `/.github/workflows/pr-review-rag-agent.yml`.

That workflow:

1. Installs the package from `pr-review-rag-agent/`
2. Runs `ruff`, `mypy`, and `pytest` inside `pr-review-rag-agent/`
3. Runs `review-agent` with `--repo-root ..` so the full parent repository is indexed and reviewed

Local root-level usage from the parent repository looks like this:

```bash
python3.12 -m venv .venv-review-agent
. .venv-review-agent/bin/activate
pip install -e './pr-review-rag-agent[dev]'
review-agent --repo-root . index
review-agent --repo-root . review --repo-owner your-org --repo-name your-repo --pr-number 123 --post-comments
```

## Local Usage

Build or refresh the embedding index:

```bash
review-agent index
```

Review a pull request and print findings to logs without posting comments:

```bash
review-agent review \
  --repo-owner your-org \
  --repo-name your-repo \
  --pr-number 123
```

Review a pull request and post inline plus summary comments:

```bash
review-agent review \
  --repo-owner your-org \
  --repo-name your-repo \
  --pr-number 123 \
  --post-comments
```

## Demo Command Sequence

```bash
python3.12 -m venv .venv
. .venv/bin/activate
pip install -e .[dev]
export GITHUB_TOKEN=ghp_xxx
export GEMINI_API_KEY=AIza...
export GEMINI_EMBEDDING_MODEL=gemini-embedding-001
export GEMINI_CHAT_MODEL=gemini-3.5-flash-lite
review-agent index
review-agent review --repo-owner your-org --repo-name your-repo --pr-number 123 --post-comments
```

## CI Workflow

The workflow lives at the repository root: `/.github/workflows/pr-review-rag-agent.yml`.

It runs on `pull_request` events for `opened`, `synchronize`, and `reopened`.

It performs these steps:

1. Checks out the repository.
2. Sets up Python 3.12.
3. Restores the local embedding index cache.
4. Installs dependencies.
5. Runs `ruff`, `ruff format --check`, `mypy`, and `pytest`.
6. Executes `review-agent review ... --post-comments`.

Required GitHub Actions configuration:

- Secret: `GEMINI_API_KEY`
- Variable or secret-backed env value: `GEMINI_EMBEDDING_MODEL`
- Variable or secret-backed env value: `GEMINI_CHAT_MODEL`
- Optional variable: `GEMINI_API_BASE`

The workflow uses the built-in `GITHUB_TOKEN` for comment posting.

## Index Reuse

The FAISS cache is stored under `.review_agent/index`.

- Chunk metadata includes `path`, `chunk_start`, `chunk_end`, `file_sha`, and `chunk_sha`.
- On rebuild, unchanged chunks reuse their stored vectors instead of calling the embeddings API again.
- The GitHub Actions workflow caches `.review_agent/index` between runs.

## Testing

```bash
ruff check .
ruff format --check .
mypy
pytest -q
```

## Troubleshooting

### No summary comment posted

- Confirm `GITHUB_TOKEN` has `pull-requests: write` and `issues: write` permissions.
- Check that the workflow is running on a PR where secrets are available.

### Inline comments do not attach

- The agent only comments on changed lines that exist on the PR head side of the diff.
- Findings that point at invalid lines are moved into the summary comment.
- GitHub can still reject comments if the PR head changes between fetch and post; those findings also move into the summary.

### Embedding index is rebuilt every run

- Ensure the embedding model and base URL are unchanged.
- Confirm `.review_agent/index` is writable and cached in CI.
- Large file filtering or file content changes will invalidate chunk hashes.

### Provider request failures

- Check `GEMINI_API_KEY`, `GEMINI_API_BASE`, `GEMINI_EMBEDDING_MODEL`, and `GEMINI_CHAT_MODEL`.
- The review command exits non-zero on provider and GitHub API failures after attempting a summary comment.

### Forked pull requests

- GitHub does not expose repository secrets to workflows triggered from untrusted forks with the standard `pull_request` event.
- For public repos, keep this limitation in mind before expecting model-backed reviews on fork PRs.
