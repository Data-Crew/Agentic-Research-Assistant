# Ingest profile families — implementation plan

The feature is **extending ingest profiles**, not “upload a paper by hand”.

A **profile family** is how a class of documents is parsed, tagged, guarded, and
queried. Local PDF ingest is one **source** into a profile (required for
operational today; extra for scientific). Airflow remains the scientific
continuous source. Do not title playbooks, docs, or the CLI as if the product
were “manual paper ingestion”.

Copy-paste this document into the **target repository** (Agent mode) and
implement it there.

| Deliverable | Role |
|---|---|
| Profile families `scientific` and `operational` | Core design — extensible inward and outward |
| `tools/ingest_local.py` | Mechanism: load local PDFs **into a chosen profile** |
| `docs/ingestion/` | Operator docs; `profiles.md` is the conceptual centre |
| Agentic playbook `ingest-profiles` | Operator asks to add docs **to a profile** |
| Example queries | Prove `domains` (corpus vs document) per family |

Do **not** invent a second OpenSearch, a second Postgres, or a knowledge-graph
extractor. This is Q&A over retrieved chunks, not semantic-engine
(claims / abstentions / ontology).

## Demo PDFs (operator machine)

These are the first documents used to **exercise each family**, not the
definition of the feature.

| Profile family | Domain inside the family | Path |
|---|---|---|
| scientific | `synthetic-population` | `data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf` |
| operational | `irs-2025` | `data/ingest_pdfs/operational/p596.pdf` |

Use these paths in docs, example queries, EXAMPLE-INVOCATION files, and the
post-change test checklist.

---

## 1. Profile families (do not dilute)

This is the centre of the change.

### Two families now

1. **scientific** — research literature for algorithm / feature work (IPF/IPU,
   copulas, KDE, knowledge graphs as literature, attention, etc.).
   **Sources today:** Airflow arXiv DAG **and** local PDFs.
2. **operational** — manuals, forms, instructions, technical pubs.
   **Sources today:** local PDFs only. A DAG is allowed later when there is a
   continuous feed; document that as current state, not a promise.

FAA is **not** a third family. It is another **domain inside operational**
(same family: parse/chunk/guardrail profile; different `domains` tag, e.g.
`faa-…`). IRS is the first operational domain (`irs-2025`).

### Extensibility (the point of the design)

- **Inward (grow a family):** more domains or more docs without a new
  `--profile`. Scientific: `cs-ai`, `synthetic-population`, `knowledge-graphs`,
  later another niche. Operational: `irs-2025`, then `faa-…`, then another
  agency corpus.
- **Outward (new family):** a new `--profile` (e.g. `legal`) only when document
  shape, chunking, or guardrail **do not fit** scientific or operational. Do
  not implement a third family in this change; **do** document the extension
  point in `profiles.md`.

The agent answers questions in the scope of the selected profile/domain. It
does not simulate populations, fill tax forms, or run semantic-engine
recognizers.

### Chunk scope (must be obvious in docs and queries)

One shared index. `/ask` and `/ask-agentic` filter with `domains` (OpenSearch
`terms` = **union / OR**, not AND). There is no document filter on `AskRequest`
unless you add an optional `doc_id` (nice-to-have, not a substitute for tags).

**Dual-tag every document that enters via local ingest:**

- **domain tag** = niche inside the family (`synthetic-population`, `irs-2025`)
- **doc tag** = that file only

**Tag convention (stick to it):**

| PDF | `--profile` (family) | Corpus tag | Doc tag (`arxiv_id` / `--doc-id`) |
|---|---|---|---|
| Ye 2009 IPU | `scientific` | `synthetic-population` | `ye-2009-ipu` |
| Pub 596 | `operational` | `irs-2025` | `irs:p596-2025` |

Query with only the domain tag → all docs in that niche (arXiv + local).
Query with only the doc tag → that PDF.
Omit `domains` → whole index.
`["synthetic-population", "ye-2009-ipu"]` is **UNION**, not AND.

Document this with asserts next to every example curl.

---

## 2. Preconditions — read the stack first

Adapt paths if the target repo renamed packages. In the course codebase:

- `Paper` model: `arxiv_id` is a unique **string** (not format-validated). Treat
  it as `doc_id` in new docs/CLI; **do not** rename the column in this change.
- Parse: `PDFParserService` / Docling.
- Store: `PaperRepository.upsert` (domain tags merge on upsert).
- Index: `HybridIndexingService` (`replace_existing=True`).
- Ask: `AskRequest.domains` → OpenSearch `terms` on `domains`.
- CLI pattern: `tools/extend_domain.py` (dry-run, host URLs, then index).
- Guardrail: `src/services/agents/prompts.py` — arXiv CS today; must become
  **profile-aware**.
- Page limit: `PDF_PARSER__MAX_PAGES` default **30** (Pub 596 is ~42 pages;
  operational family needs a higher default).
- Fake citations: `https://arxiv.org/pdf/{id}.pdf` in `src/routers/ask.py`,
  `src/services/agents/retrieval.py`, Ollama client, Telegram bot.
- Playbook layout: SPEC / PROMPT / skills / EXAMPLE-INVOCATION / operator docs.
  PROMPT.md is tool-agnostic (no vendor UI steps).
- Docs style: short, operator-first, copy-paste curls
  (`docs/domain-extension/guide.md`, `docs/agentic-rag/example-queries.md`).

Host vs container (same as domain-extension):

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db
OPENSEARCH__HOST=http://localhost:9200
```

API: `POST http://localhost:8000/api/v1/ask-agentic` (confirm port in the
target repo).

---

## 3. CLI `tools/ingest_local.py`

Local files are a **source into `--profile`**. The script must require a
family; it is not a generic “ingest papers” tool without a profile.

Python (not bash), same host-local env pattern as `extend_domain.py`.

### Flags

- `--profile scientific|operational` (required unless set in manifest)
- `--dir DIR` and/or `--pdf FILE` (repeatable)
- `--domains TAG [TAG...]` (required; at least the corpus tag **inside** the
  family)
- `--doc-id ID` only for a **single-file** ingest; for batches derive from stem
  (slugify filename). Scientific: `ye-2009-ipu` style; operational: `irs:…` /
  later `faa:…`
- `--include GLOB_OR_NAME` (repeatable). If any include is set, **only** those
  files (relative to `--dir`)
- `--exclude GLOB_OR_NAME` (repeatable). Subtracted last
- `--recursive` default **off**
- `--manifest PATH` optional YAML (CLI overrides manifest on conflict)
- `--dry-run` lists files, ids, tags, exclusions; **no** DB / OpenSearch writes
- `--skip-index` optional
- Metadata overrides: `--title`, `--authors` (comma), `--abstract`,
  `--published-date`. If omitted: title from PDF/parse/filename; authors
  `["unknown"]` or `["IRS"]` for operational; abstract = first substantial
  paragraph or title
- Operational family: `--max-pages` default **≥ 50**. Do not use 30. Scientific
  can keep 30 unless the PDF is larger.

**Precedence:** include (if any) else all `*.pdf` in dir (non-recursive) → minus
exclude. File in both include and exclude → **excluded**.

**One run = one `--profile`.** If the file set looks mixed (IRS + methods paper
without includes) or profile is missing, refuse and ask. Do not ingest two
families in one invocation.

**Pipeline per PDF:** Docling parse → `PaperCreate` / `upsert` (`arxiv_id` =
document id string) → `domains` = corpus tags + doc tag →
`HybridIndexingService`. `pdf_url` = absolute `file://` or original path;
**do not** invent arxiv.org URLs.

Dry-run output: one line per file (`path`, `doc_id`, `domains`, include/exclude
reason if skipped).

Manifest example (profile is first-class):

```yaml
profile: scientific
domains: [synthetic-population]
include:
  - Methodology_to_match_distributions_of_both_househo.pdf
exclude:
  - "*draft*"
```

Tests: include/exclude/precedence, slug ids, dry-run does not write, refuse
mixed profile. Unit-test the file picker without live OpenSearch.

### Canonical demo commands

Scientific family (Ye 2009 → domain `synthetic-population`):

```bash
uv run python tools/ingest_local.py \
  --profile scientific \
  --pdf data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --doc-id ye-2009-ipu \
  --dry-run

POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile scientific \
  --pdf data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --doc-id ye-2009-ipu
```

Expect tags `synthetic-population` **and** `ye-2009-ipu`.

Operational family (Pub 596 → domain `irs-2025`):

```bash
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf data/ingest_pdfs/operational/p596.pdf \
  --domains irs-2025 \
  --doc-id irs:p596-2025 \
  --dry-run

POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf data/ingest_pdfs/operational/p596.pdf \
  --domains irs-2025 \
  --doc-id irs:p596-2025
```

Expect tags `irs-2025` **and** `irs:p596-2025`.

Verify with `tools/inspect_db.py --arxiv-id ye-2009-ipu` and
`--arxiv-id irs:p596-2025` (extend inspect if needed).

---

## 4. Serving fixes (required)

Guardrail and citations must follow **profile / domain**, not “is this an arXiv
paper?”.

1. **Citations:** anywhere that builds `https://arxiv.org/pdf/{arxiv_id}.pdf`:
   if id looks like `irs:` / `ye-2009-ipu` / non-arXiv, use stored `pdf_url` or
   omit a fake HTTP URL (title + id is fine). OpenSearch mapping is
   `dynamic: strict` and may lack `pdf_url` on chunks — denormalize at index
   time if the mapping can be extended backward-compatibly; otherwise use
   title/id in `sources`.
2. **Guardrail / agent prompts:** parameterize by request `domains` / family.
   Scientific stays research-assistant. Operational allows IRS/FAA-style
   questions when `domains` includes an operational tag (`irs-*` or a small
   allowlist in settings). Do **not** globally disable the guardrail.
   Tax questions with only `synthetic-population` → out of scope, and vice versa.
3. Optional: `doc_id` on `AskRequest` mapped to OpenSearch `term` on `arxiv_id`.
   Dual tags remain the documented way even if you add this.

---

## 5. Documentation `docs/ingestion/`

`profiles.md` is the conceptual centre. Local-file how-to is a **source**
chapter, not the title of the feature.

```text
docs/ingestion/
├── README.md           ← families, inward/outward extension, shared index
├── profiles.md         ← scientific vs operational; IRS then FAA; new family
├── local-source.md     ← CLI into a profile; Ye + Pub 596 checklist
└── example-queries.md  ← many curls; domains corpus vs document
```

Link from `docs/README.md` and `docs/paper-curator-guide.md`.

### README.md (one screen)

- Two profile **families**; what a family vs a domain is
- Shared index; `domains` chooses scope
- Sources: scientific = DAG + local; operational = **local until a DAG exists**
- Extensible **inward** (IRS → FAA) and **outward** (new `--profile`)
- Pointers to the other three files

### profiles.md (do not bury this)

| Family | What | Origin today | Example domains | Chunker |
|---|---|---|---|---|
| scientific | papers / methods | Airflow **and** local PDF | `cs-ai`, `synthetic-population`, `knowledge-graphs` | existing paper chunker |
| operational | forms, instructions, pubs | **local PDF only** (DAG later) | `irs-2025`, later `faa-…` | paper chunker as MVP; rule/line chunking is future |

State clearly:

- FAA is **not** a new family; it is another operational domain.
- A new family is for a new document kind that needs its own parse / chunk /
  guardrail.
- Growing inward does not require new FastAPI apps.

### local-source.md (checklist “after the change”)

How to put files **into** a family. Include the canonical demo commands.
Directory ingest: `--dir`, `--include`, `--exclude`, `--dry-run` first.

Checklist:

1. Dry-run Ye → listed under `--profile scientific`
2. Ingest Ye → inspect_db / hybrid-search hit
3. curl **doc tag** `ye-2009-ipu` → Ye only
4. curl **domain** `synthetic-population` → may include arXiv papers; not a bug
5. Ingest Pub 596 under `--profile operational` → `irs:p596-2025` vs `irs-2025`
6. IRS question with only scientific domains → guardrail / out of scope

### example-queries.md — do not skimp

Every block: purpose, **profile family**, `domains`, `top_k`, full `curl` to
`POST /api/v1/ask-agentic`, **assert** (what sources / titles should or may
appear). Mark operational blocks “requires operational family ingest”.

Use real `AskRequest` fields: `query`, `top_k`, `use_hybrid`, `model`,
`domains`. Keep `model` as the project default unless docs already standardize
another.

Include at least **8 scientific** and **8 operational** curls, split across
corpus vs document tags. Demonstrating `domains` **per family** is the point.

**Scientific — corpus** (`"domains": ["synthetic-population"]`): Ye + any arXiv
already in the niche.

- How IPF and IPU differ, and when to use each (reconstruct a demographic
  profile vs synthesize a local population)
- How IPU matches household **and** person attributes vs IPF household-only
- Implement IPU/IPF: write a prompt/spec for a simulator (may mix corpus)
- Cross-domain optional: `synthetic-population` + `knowledge-graphs` (union);
  note that the IPU paper may not win `top_k`

**Scientific — document** (`"domains": ["ye-2009-ipu"]`):

- Step-by-step IPU from **this** paper
- Idea of the abstract
- Maricopa County / block-group illustration
- Write an implementation prompt grounded only in this paper
- What this paper says IPF cannot control

**Scientific — whole index:** omit `domains`; warn it mixes `cs-ai` + niches.

**Operational — corpus** (`"domains": ["irs-2025"]`): all IRS PDFs ingested
(at first only Pub 596). Later, adding FAA uses a **different domain tag**,
not a different family.

- When must a taxpayer file Schedule SE? (thin until SE is ingested — say so)
- 2025 EIC AGI limits MFJ by number of qualifying children
- Rule 8 qualifying child tests
- Earned income for EIC vs general income
- Optional methods on Schedule SE vs EIC (`top_k` 8) — may need SE ingested
- Tiebreaker rules for qualifying child
- Investment income cap 2025

**Operational — document** (`"domains": ["irs:p596-2025"]`):

- Chapter 1 rules for everyone (summary)
- Max EIC amounts 2025
- Worksheet A vs B (self-employed)
- Form 8862 / disallowance (2-year / 10-year) if in Pub 596

---

## 6. Agentic playbook `ingest-profiles`

The playbook adds documents **to a profile family** (and a domain inside it).
It is not “the manual paper ingest playbook”.

Same conventions as `domain-extension`.

```text
agentic-playbooks/
├── specs/ingest-profiles/SPEC.md
├── ingest-profiles/
│   ├── PROMPT.md
│   ├── EXAMPLE-INVOCATION-SCIENTIFIC-YE-2009.md
│   ├── EXAMPLE-INVOCATION-SCIENTIFIC-DIRECTORY.md
│   ├── EXAMPLE-INVOCATION-OPERATIONAL-IRS.md
│   └── EXAMPLE-INVOCATION-OPERATIONAL-DIRECTORY.md
└── skills/ingest-profiles-onboard/SKILL.md
```

Update `agentic-playbooks/README.md` and `skills/README.md`. Name the playbook
**ingest profiles** in those indexes; mention local PDF as the source used
today for operational (and optionally scientific).

### SPEC.md gates

- One **profile family** per run
- Dual tags written (domain + doc)
- Dry-run lists exactly the PDFs that would ingest (include/exclude)
- Ingest only if `ingest: yes`
- After ingest: row in Postgres, `pdf_processed`, chunks in OpenSearch for
  that `arxiv_id` / doc id
- Refuse mixed families
- Non-recursive unless asked

### PROMPT.md (process only)

Inputs: `profile` (family, required), `dir` and/or `pdf`, `domains` (corpus
inside the family), optional includes / excludes / manifest, `ingest` default
**no**.

Steps: resolve file set → dry-run CLI → show list to operator → ingest CLI
only if yes → point to `docs/ingestion/example-queries.md` for the matching
curl (doc tag vs domain tag). Do not write ad-hoc ingest Python in the chat.

### SKILL.md

Required inputs table like `domain-extension-onboard`. `ingest: no` default.
`recursive: no` default. **Stop if `profile` is missing** — that is the family.
After success, print the two curls (corpus vs document).

### EXAMPLE-INVOCATION-*.md

Copy-paste blocks in the same style as
`EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md` (`Follow PROMPT.md and SPEC.md …`).

Each example must state the **family** (`scientific` | `operational`), that
operational has no DAG yet, scientific DAG is unchanged, `domains` union
semantics, and that FAA would be the same family with another domain tag.

1. **SCIENTIFIC-YE-2009** — family scientific, PDF
   `data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf`,
   `domains: synthetic-population`, `doc-id: ye-2009-ipu`, `ingest: yes` only
   if asked, then curl with `ye-2009-ipu` and with `synthetic-population`.
2. **SCIENTIFIC-DIRECTORY** — `--dir`, include/exclude or manifest, dry-run
   first (example dir `/home/federico/Downloads` with
   `--include Methodology_to_match_distributions_of_both_househo.pdf`).
3. **OPERATIONAL-IRS** — family operational,
   `data/ingest_pdfs/operational/p596.pdf`, `irs-2025` + `irs:p596-2025`, note
   guardrail and max-pages, two curls.
4. **OPERATIONAL-DIRECTORY** — folder of IRS PDFs, exclude drafts, **same
   family**, dry-run, then optional ingest.

---

## 7. Out of scope (do not do)

- semantic-engine merge, recognizers, topic modeling, Neo4j, TTL ontology
- New Postgres instance or new OpenSearch cluster
- Renaming `arxiv_id` globally
- Gradio upload UI
- Airflow DAG for IRS (operational family stays local-source until a real feed)
- Operational rule/line chunker (MVP = existing paper chunker; mention as
  follow-up in `profiles.md`)
- Filling tax forms or running IPU
- A third `--profile` in this change

---

## 8. Definition of done

- [ ] Profile families `scientific` and `operational` are first-class (`--profile`,
      docs, playbook, guardrail)
- [ ] Inward/outward extension explained in `docs/ingestion/profiles.md`
      (IRS → FAA is inward; new family is outward)
- [ ] `tools/ingest_local.py` dry-run + ingest **into a profile**, include/exclude,
      manifest, one family per run
- [ ] Dual tags; Ye path and Pub 596 path documented with the Downloads paths
      above
- [ ] Citations not fake-arxiv for non-arXiv ids
- [ ] Guardrail follows family / operational domains
- [ ] `docs/ingestion/*` as specified; example-queries has many curls and
      `domains` asserts per family
- [ ] Playbook `ingest-profiles` SPEC + PROMPT + skill + four EXAMPLE-INVOCATION
      files
- [ ] Playbook and skills READMEs describe **profiles**, not “manual papers”
- [ ] Tests for file selection / dry-run / refuse mixed family
- [ ] Operator can follow `docs/ingestion/local-source.md` + `profiles.md`
      without this plan

Ask only if profile / tag naming would conflict with existing playbook ids
(`synthetic-population`, `cs-ai`, `knowledge-graphs` must stay reusable as
corpus tags inside the scientific family).
