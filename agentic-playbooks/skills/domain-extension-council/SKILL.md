---
name: domain-extension-council
description: >-
  Multi-perspective review of a bibliographic domain playbook before ingest.
  Runs a small council: query linguist, domain scientist, and ingestion
  operator. Use when the operator wants a panel review of
  agentic-playbooks/domain-extension work.
---

# Domain Extension Council

Agent-agnostic skill: any coding agent can follow this file. Prefer spawning
separate sub-agents / parallel tasks when the host tool supports it; otherwise
run three explicit sequential passes in one session.

## When to use

- A domain YAML exists (or was just drafted via `domain-extension/PROMPT.md`) and
  the operator wants a structured multi-perspective review before ingest.
- Operator asks for a "council", "panel", or multi-perspective check on the query.

## Council roles

| Role | Focus |
|---|---|
| Query linguist | Phrase vs token quality, OR/ANDNOT structure, false-positive risk |
| Domain scientist | Coverage of the research niche; missing methods; off-topic fields |
| Ingestion operator | Dry-run titles, page-limit risk, host vs Docker URLs, index delay |

Each role must read:

1. `agentic-playbooks/specs/domain-extension/SPEC.md` (acceptance contract)
2. `agentic-playbooks/domain-extension/PROMPT.md` (process)
3. The target `domains/<id>.yaml`
4. Latest dry-run output from `tools/extend_domain.py --playbook <id> --dry-run`

## Protocol

1. Ensure a dry-run exists; if not, run one.
2. Collect the three reviews (bullets + severity: blocker / warn / note), mapped
   to SPEC gates (YAML contract, dry-run topical fit, noise).
3. Merge into a short decision using the SPEC council rules:
   - **Approve** → operator may ingest
   - **Revise** → list concrete YAML edits, then re-dry-run
4. Apply approved revisions to the YAML when the operator agrees.
5. Do not start a large ingest unless the operator explicitly asks after approval.

## How to invoke (any agent)

```text
Follow agentic-playbooks/skills/domain-extension-council/SKILL.md for playbook
<id>. Run a fresh dry-run, then council-review before I ingest.
```

## Combine with loop

```text
Follow domain-extension-loop; after each dry-run, run a lightweight council
pass (domain-extension-council) and stop when the council approves twice.
```
