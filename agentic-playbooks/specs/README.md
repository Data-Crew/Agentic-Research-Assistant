# Specs (acceptance contracts)

Specs define **what “done” means**. They are tool-agnostic and separate from:

| Layer | Answers |
|---|---|
| `*/PROMPT.md` | How to do the work (process) |
| `skills/*/SKILL.md` | How an agent should run / iterate / review |
| `specs/*/SPEC.md` | Acceptance criteria and quality gates |
| `docs/` | Operator invocation and CLI ops |

Agents (and humans) should treat a SPEC as the checklist to pass before claiming
success. Skills such as the domain-extension council should judge against the
matching SPEC.

## Available specs

| Spec | Covers |
|---|---|
| [`domain-extension/`](./domain-extension/) | Domain YAML shape, dry-run quality, ingest done criteria |
