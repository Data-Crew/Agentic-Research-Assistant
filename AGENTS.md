# Agents: read first

Instructions for any agent, human or AI, working in this repository, whatever
the task.

## Before you start

Read [`docs/development/decision-log.md`](docs/development/decision-log.md).
It is the project's memory across sessions and agents:

- **Current state** says what is on `main`, what runs, and the latest
  measured counts.
- **What's pending** lists the open items.
- **Do not run** lists the commands that are forbidden or need the owner's
  approval.
- **Decisions** and **Incidents** explain why the rules exist.

Documentation index: [`docs/README.md`](docs/README.md). Operator quickstart:
[`README.md`](README.md).

## How work is done here

- **One branch and one worktree per task, from `main`.** For example:
  `git worktree add ../ara-<task> -b <type>/<name> main`. The main checkout
  stays on `main`, because Airflow mounts its working tree and runs whatever
  is checked out there.
- **Commit locally; the owner pushes** (D-007). Do not run `git push` or open
  PRs unless the owner asks you to in that session. Hand over the exact push
  command.
- **PRs merge with a merge commit, not squash.** The log cites commit hashes.
- **No AI attribution.** Commit messages, PR titles and PR descriptions never
  mention an AI tool or agent (Claude, Devin, Cursor, Grok, …): no
  `Co-Authored-By` trailer, no "Generated with …" line.
- **Paid or data-changing commands need the owner's approval for that exact
  command.** That covers anything that calls Jina or writes to OpenSearch or
  Postgres. Implementing agents also ask before connecting to real services
  (D-006). If an approved command fails, stop and report; do not try a
  variant.
- **Checks:** `uv run pytest` (unit tests, services mocked) and
  `uv run ruff check` / `uv run ruff format --check`.
- **In your delivery,** list every command you ran besides tests.
- **After a change to code the API serves, or to `.env`,** the owner rebuilds
  the API with `make api` (`docker compose up -d --build --force-recreate api`,
  then waits for `/api/v1/health` and prints it).

## When you finish

In the same branch, update the decision log:

1. **Rewrite** "Current state" and "What's pending" so they are true now.
   Delete what no longer holds; do not stack a new paragraph on top.
2. **Add a dated entry** at the top of "History" describing what landed and
   anything measured or run, with the numbers and how they were measured.
3. **Add a Decision** when you change direction, or an **Incident** when
   something breaks.

A PR check (`.github/workflows/decision-log.yml`) fails when a PR changes code
or runtime config without touching the decision log. Commit the log update in
the same branch as the change.
