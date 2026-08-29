# Agentic Playbooks

Reusable prompts, specs, domain assets, and skills that help an **agent or a
human** operate the Paper Curator beyond the default course flow.

Everything here is **tool-agnostic**: no vendor-specific UI steps. Operator
invocation lives in [`docs/domain-extension/guide.md`](../docs/domain-extension/guide.md).

## Layout

```text
agentic-playbooks/
├── README.md
├── specs/                    # acceptance contracts (“done” criteria)
│   └── domain-extension/
│       └── SPEC.md
├── domain-extension/         # bibliographic niche expansion
│   ├── PROMPT.md             # process: draft a domain from a seed
│   ├── EXAMPLE-INVOCATION-*.md  # copy-paste demo prompts per niche
│   └── domains/              # YAML consumed by tools/extend_domain.py
│       ├── _template.yaml
│       └── *.yaml
├── ingest-profiles/          # add local PDFs to a profile family
│   ├── PROMPT.md             # process: one family, one run
│   └── EXAMPLE-INVOCATION-*.md  # scientific / operational examples
└── skills/                   # how to *run* playbooks (loop, council, …)
    ├── README.md
    ├── domain-extension-loop/
    ├── domain-extension-council/
    ├── domain-extension-onboard/
    └── ingest-profiles-onboard/
```

Future playbooks as siblings under `domain-extension/`, with matching entries
under `specs/` and `skills/` when useful.

## Separation of concerns

| Layer | Lives in | Answers |
|---|---|---|
| Spec | `specs/*/SPEC.md` | What does “done” / quality look like? |
| Process | `*/PROMPT.md` | What steps produce a good domain YAML? |
| Skills | `skills/*/SKILL.md` | How should an agent iterate or review? |
| Domains | `domain-extension/domains/*.yaml` | Concrete query + seed for the CLI |
| Ops docs | `docs/domain-extension/guide.md` | How to invoke, CLI flags, inspect DB |

## Domain extension

| Asset | Role |
|---|---|
| `specs/domain-extension/SPEC.md` | YAML + dry-run + ingest acceptance |
| `domain-extension/PROMPT.md` | Create/update a domain YAML from a seed |
| `domain-extension/EXAMPLE-INVOCATION-*.md` | Ready-to-paste invocation examples (synthpop, KG, …) |
| `domain-extension/domains/*.yaml` | Query + seed provenance |
| `skills/domain-extension-loop/` | Iterate until dry-run gates pass |
| `skills/domain-extension-council/` | Multi-perspective review against the SPEC |
| `tools/extend_domain.py` | Load YAML and ingest matching arXiv papers |

## Ingest profiles

| Asset | Role |
|---|---|
| `specs/ingest-profiles/SPEC.md` | Acceptance for adding local PDFs to a profile family |
| `ingest-profiles/PROMPT.md` | Ingest one family, one run, dry-run first |
| `ingest-profiles/EXAMPLE-INVOCATION-*.md` | Scientific and operational copy-paste invocations |
| `skills/ingest-profiles-onboard/SKILL.md` | End-to-end: dry-run → optional ingest → verify |
| `tools/ingest_local.py` | Local-PDF source into `scientific` or `operational` |

Use this for local PDFs today. The `operational` family is local-PDF-only until a
DAG exists; `scientific` already has the arXiv DAG.

Full operator guide: [`docs/ingestion/local-source.md`](../docs/ingestion/local-source.md) and [`docs/ingestion/profiles.md`](../docs/ingestion/profiles.md).
