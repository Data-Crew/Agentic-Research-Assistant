# Agentic skills (project)

Skills tell an agent *how to run* playbooks under `agentic-playbooks/`. They are
**tool-agnostic**: written for any coding agent (Cursor, Claude Code, Devin,
Codex, etc.). Copy-paste or `@`-attach the `SKILL.md` into whatever runner you use.

| Skill | Purpose |
|---|---|
| [`domain-extension-loop/`](./domain-extension-loop/) | Iterate PROMPT → YAML → dry-run until the query is clean |
| [`domain-extension-council/`](./domain-extension-council/) | Multi-perspective review before ingest |
| [`domain-extension-onboard/`](./domain-extension-onboard/) | End-to-end: seeds → YAML → dry-run → optional ingest + daily Airflow + EXAMPLE-INVOCATION |
| [`ingest-profiles-onboard/`](./ingest-profiles-onboard/) | End-to-end: local PDFs → dry-run → optional ingest into `scientific` or `operational` family |

| Layer | Location | Role |
|---|---|---|
| Spec (done criteria) | [`../specs/domain-extension/SPEC.md`](../specs/domain-extension/SPEC.md) | Acceptance gates |
| Process (what to do) | [`../domain-extension/PROMPT.md`](../domain-extension/PROMPT.md) | Domain-extension procedure |
| Skills (how to run it) | this directory | Loop / council / onboard execution patterns |
| Operator docs | [`../../docs/domain-extension/guide.md`](../../docs/domain-extension/guide.md) | Invocation, CLI, inspect DB |
| Ingest profiles spec | [`../specs/ingest-profiles/SPEC.md`](../specs/ingest-profiles/SPEC.md) | Local-PDF ingest acceptance |
| Ingest profiles process | [`../ingest-profiles/PROMPT.md`](../ingest-profiles/PROMPT.md) | Ingest into a profile family |
| Ingest profiles skill | [`ingest-profiles-onboard/`](./ingest-profiles-onboard/) | Local-PDF onboard end-to-end |
| Ingest profiles docs | [`../../docs/ingestion/local-source.md`](../../docs/ingestion/local-source.md) | CLI and operator how-to |

Do not put vendor-specific UI steps inside playbook `PROMPT.md` files — keep those
in `docs/` or in a thin adapter note outside this tree if needed.
