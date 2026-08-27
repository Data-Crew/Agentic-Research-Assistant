---
name: domain-extension-onboard
description: >-
  End-to-end bibliographic domain onboarding from one or more seed papers:
  draft domains/<id>.yaml via PROMPT.md, dry-run until SPEC gates pass, optional
  council, ingest with extend_domain.py, wire the niche into the Airflow daily
  DAG, and optionally write EXAMPLE-INVOCATION-<ID>.md. Use when the operator
  wants "give me seeds and onboard the domain" rather than only a dry-run loop.
---

# Domain Extension Onboard

Agent-agnostic skill: any coding agent can follow this file.

This skill **orchestrates** existing assets — it does not replace them:

| Layer | Asset |
|---|---|
| Acceptance | [`../../specs/domain-extension/SPEC.md`](../../specs/domain-extension/SPEC.md) |
| YAML procedure | [`../../domain-extension/PROMPT.md`](../../domain-extension/PROMPT.md) |
| Dry-run loop (optional reuse) | [`../domain-extension-loop/SKILL.md`](../domain-extension-loop/SKILL.md) |
| Pre-ingest review (optional) | [`../domain-extension-council/SKILL.md`](../domain-extension-council/SKILL.md) |
| Operator docs | [`../../../docs/domain-extension/guide.md`](../../../docs/domain-extension/guide.md) |

## When to use

- Operator provides **one or more** seed titles + abstracts and wants a new niche
  ready for search **and** (optionally) daily Airflow renewal.
- Prefer this over pasting only an `EXAMPLE-INVOCATION-*.md` when the goal is
  full onboarding, not a teaching demo.

Do **not** use this skill to silently enlarge an existing niche that should stay
narrow (e.g. stuffing graph-traversal into `knowledge-graphs`). Prefer a new
`id` when the research questions and arXiv phrases diverge.

## Required inputs

| Input | Required | Notes |
|---|---|---|
| `id` | yes | kebab-case niche name (filename stem); not a vendor/tool |
| Seeds (`title` + `abstract`) | yes (≥1) | More seeds OK if they share one niche |
| `keywords` / exclusions | optional | Operator hints |
| `ingest` | default **no** | Set `yes` only when operator asks |
| `daily` | default **no** | Set `yes` to append to daily Airflow niches |
| `write_example_invocation` | default **yes** if new domain | Docs artifact; not a pipeline gate |
| `max_results` | default `10` | Dry-run and first ingest size |
| `council` | default **yes** before ingest | Skip only if operator says so |

## Protocol

### Phase 1 — Draft / refine playbook

1. Read SPEC + execute
   [`../../domain-extension/PROMPT.md`](../../domain-extension/PROMPT.md)
   with all seeds (merge core phrases; one niche, one `id`).
2. Write or update
   `agentic-playbooks/domain-extension/domains/<id>.yaml`
   from `_template.yaml`.
3. If the niche overlaps an existing playbook, stop and ask the operator whether
   to refine that YAML instead of creating a second overlapping domain.

### Phase 2 — Dry-run until SPEC gates pass

Reuse the loop skill protocol (or run the same steps inline):

```bash
uv run python tools/extend_domain.py --playbook <id> --max-results <N> --dry-run
```

- Score topical fit / noise / stability per SPEC (≥ ~70% on-niche titles).
- Tighten `include_any` / `exclude_categories` when noisy (bare tokens like
  `graph traversal` alone are usually too broad — prefer quoted method phrases).
- Stop Phase 2 when SPEC dry-run acceptance passes **and** two consecutive
  dry-runs look equivalently clean (or the operator says stop).

Do **not** ingest during Phase 2.

### Phase 3 — Optional council

If `council: yes` (default before any ingest):

```text
Follow agentic-playbooks/skills/domain-extension-council/SKILL.md for playbook <id>.
```

- **Approve** → continue
- **Revise** → apply YAML edits, re-dry-run, re-council if needed

### Phase 4 — Ingest (only if `ingest: yes`)

Host networking (outside Docker):

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://ara_user:ara_password@localhost:5432/ara_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/extend_domain.py \
  --playbook <id> --max-results <N> --index-delay 2
```

Confirm papers are tagged `domains=[<id>]`. Spot-check hybrid-search:

```bash
curl -s -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d "{\"query\":\"<niche phrase>\",\"size\":5,\"use_hybrid\":true,\"domains\":[\"<id>\"]}"
```

### Phase 5 — Daily Airflow (only if `daily: yes`)

Append `<id>` to the niche list (keep existing niches unless the operator asks
to replace them):

1. `.env` and [`.env.example`](../../../.env.example):

```bash
ARXIV__DAILY_DOMAIN_PLAYBOOKS=synthetic-population,knowledge-graphs,<id>
```

2. Defaults in code so fresh checkouts match docs:

- `DEFAULT_DAILY_DOMAIN_PLAYBOOKS` in
  [`src/services/arxiv/domains.py`](../../../src/services/arxiv/domains.py)
- `ArxivSettings.daily_domain_playbooks` default in
  [`src/config.py`](../../../src/config.py)

3. Short doc touch if those files list the default niches explicitly:
   [`docs/airflow-dag/concepts.md`](../../../docs/airflow-dag/concepts.md),
   [`docs/domain-extension/guide.md`](../../../docs/domain-extension/guide.md).

4. Remind the operator to reload Airflow env:

```bash
docker compose up -d airflow
```

Daily runs only fetch **that day’s** niche hits. Historical coverage still comes
from Phase 4 (`extend_domain.py`).

### Phase 6 — Optional EXAMPLE-INVOCATION (docs)

If `write_example_invocation: yes`, create:

`agentic-playbooks/domain-extension/EXAMPLE-INVOCATION-<ID-UPPER-KEBAB>.md`

Mirror the structure of
[`EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md`](../../domain-extension/EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md):

- Link to `PROMPT.md` + SPEC + this skill / guide
- Paste-ready agent prompt with the seed(s)
- Expected dry-run command
- Note that ingest / daily are **opt-in** (point at this onboard skill)

Link the new example from
[`docs/domain-extension/README.md`](../../../docs/domain-extension/README.md)
and the “Worked examples” list in the guide when present.

## Safety defaults

| Action | Default |
|---|---|
| Large / unbounded ingest | **Forbidden** unless operator sets `max_results` and `ingest: yes` |
| Changing `.env` / daily defaults | **Only** when `daily: yes` |
| Committing | **Never** unless the operator asks |
| Overwriting an unrelated domain YAML | **Forbidden** |

## How to invoke (any agent)

### Minimal (YAML + dry-run only)

```text
Follow agentic-playbooks/skills/domain-extension-onboard/SKILL.md

Domain id: <id>
Seeds:
- title: <TITLE>
  abstract: <ABSTRACT>

ingest: no
daily: no
```

### Full onboard (ingest + daily + example invocation)

```text
Follow agentic-playbooks/skills/domain-extension-onboard/SKILL.md

Domain id: graph-traversal
Seeds:
- title: <TITLE_1>
  abstract: <ABSTRACT_1>
- title: <TITLE_2>
  abstract: <ABSTRACT_2>

Notes:
- Prefer algorithmic graph traversal (BFS, DFS, shortest path, random walk);
  exclude locomotion / unrelated "traverse" senses when noisy.

ingest: yes
daily: yes
council: yes
max_results: 10
write_example_invocation: yes
```

### After a failed ask-agentic (gap confirmed)

```text
Follow agentic-playbooks/skills/domain-extension-onboard/SKILL.md
Domain id: <id>
Seeds: <title + abstract>
Reason: ask-agentic graded 0 relevant under domains [<existing>]; onboard a
separate niche. ingest: yes; daily: yes.
```

## Done checklist

- [ ] `domains/<id>.yaml` exists and matches SPEC YAML contract
- [ ] Dry-run gates passed (and stable if looped)
- [ ] Council approve (if required) before ingest
- [ ] Ingest done **only if** requested; hybrid-search smoke with `domains: ["<id>"]`
- [ ] Daily list updated **only if** requested; operator told to restart Airflow
- [ ] EXAMPLE-INVOCATION written/linked **only if** requested
- [ ] Short summary for the operator: id, dry-run fit, what was ingested, daily status
