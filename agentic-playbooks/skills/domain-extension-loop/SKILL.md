---
name: domain-extension-loop
description: >-
  Run bibliographic domain extension on a recurring loop: draft/refine a domain
  YAML from agentic-playbooks/domain-extension/PROMPT.md, dry-run
  tools/extend_domain.py, tighten the query, repeat until the result set looks
  on-topic. Use when the operator wants iterative refinement of a domain playbook.
---

# Domain Extension Loop

Agent-agnostic skill: any coding agent (Cursor, Claude Code, Devin, etc.) can
follow this file. The playbook process itself lives in
[`../../domain-extension/PROMPT.md`](../../domain-extension/PROMPT.md).

## When to use

- Iterate on a new or existing domain playbook until arXiv dry-runs look clean.
- Operator asks for a timed or multi-pass refinement loop on domain ingestion.

## Loop protocol

On each tick:

1. Read [`../../specs/domain-extension/SPEC.md`](../../specs/domain-extension/SPEC.md)
   (acceptance) and execute
   [`../../domain-extension/PROMPT.md`](../../domain-extension/PROMPT.md)
   with the operator's seed (title, abstract, constraints).
2. Write or update `agentic-playbooks/domain-extension/domains/<id>.yaml`.
3. Dry-run:

```bash
uv run python tools/extend_domain.py --playbook <id> --max-results 10 --dry-run
```

4. Score the dry-run against the SPEC gates (topical fit, noise, stability).
   If failing, refine `include_any` / `exclude_categories`.
5. Summarize what changed vs the previous tick.
6. Stop when SPEC dry-run acceptance passes and two consecutive dry-runs look
   stable, or the operator says stop.

Do **not** run a large ingest on every tick unless the operator asked for it.

## How to invoke (any agent)

Paste or attach this skill and state the seed:

```text
Follow agentic-playbooks/skills/domain-extension-loop/SKILL.md
with seed: <title + abstract + constraints>.
Keep refining the domain YAML and dry-run until titles are on-topic;
stop when two consecutive dry-runs look stable.
```

If your runner supports recurring or scheduled agent turns (cron-like agent runs,
multi-step workflows, etc.), schedule ticks every N minutes with the same
instruction. The skill content does not depend on any vendor.

## Host networking reminder

When running `tools/*` on the host (not inside Docker), set:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://ara_user:ara_password@localhost:5432/ara_db
OPENSEARCH__HOST=http://localhost:9200
```

Dry-run does not need Postgres.
