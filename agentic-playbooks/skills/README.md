# Agentic skills (project)

Skills tell an agent *how to run* playbooks under `agentic-playbooks/`. They are
**tool-agnostic**: written for any coding agent (Cursor, Claude Code, Devin,
Codex, etc.). Copy-paste or `@`-attach the `SKILL.md` into whatever runner you use.

| Skill | Purpose |
|---|---|
| [`domain-extension-loop/`](./domain-extension-loop/) | Iterate PROMPT → YAML → dry-run until the query is clean |
| [`domain-extension-council/`](./domain-extension-council/) | Multi-perspective review before ingest |
| [`domain-extension-onboard/`](./domain-extension-onboard/) | End-to-end: seeds → YAML → dry-run → optional ingest + daily Airflow + EXAMPLE-INVOCATION |

| Layer | Location | Role |
|---|---|---|
| Spec (done criteria) | [`../specs/domain-extension/SPEC.md`](../specs/domain-extension/SPEC.md) | Acceptance gates |
| Process (what to do) | [`../domain-extension/PROMPT.md`](../domain-extension/PROMPT.md) | Domain-extension procedure |
| Skills (how to run it) | this directory | Loop / council / onboard execution patterns |
| Operator docs | [`../../docs/domain-extension/guide.md`](../../docs/domain-extension/guide.md) | Invocation, CLI, inspect DB |

Do not put vendor-specific UI steps inside playbook `PROMPT.md` files — keep those
in `docs/` or in a thin adapter note outside this tree if needed.
