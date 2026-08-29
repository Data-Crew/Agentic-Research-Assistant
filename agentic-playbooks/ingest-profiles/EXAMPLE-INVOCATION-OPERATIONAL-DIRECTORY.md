# Example invocation: Ingest a directory of operational PDFs (IRS)

Copy-paste into any agent runner (Cursor CLI, Claude Code, Devin, etc.).  
Process: [`PROMPT.md`](./PROMPT.md) · Acceptance: [`../specs/ingest-profiles/SPEC.md`](../specs/ingest-profiles/SPEC.md)  
Operator guide: [`../../docs/ingestion/local-source.md`](../../docs/ingestion/local-source.md)

This example ingests a whole folder of IRS PDFs, excluding draft files, while
staying in the **same `operational` family**. FAA, when added, would be another
domain inside `operational` (`faa-…`), not a new `--profile`.

Related: [`EXAMPLE-INVOCATION-SCIENTIFIC-YE-2009.md`](./EXAMPLE-INVOCATION-SCIENTIFIC-YE-2009.md), [`EXAMPLE-INVOCATION-SCIENTIFIC-DIRECTORY.md`](./EXAMPLE-INVOCATION-SCIENTIFIC-DIRECTORY.md), [`EXAMPLE-INVOCATION-OPERATIONAL-IRS.md`](./EXAMPLE-INVOCATION-OPERATIONAL-IRS.md)

---

## Directory ingest with excludes

```text
Follow agentic-playbooks/ingest-profiles/PROMPT.md and satisfy
agentic-playbooks/specs/ingest-profiles/SPEC.md to add a directory of local
PDFs to the operational profile family.

Directory: /home/federico/Downloads
Profile: operational
Domains: irs-2025
Exclude: *draft*, *old*
Ingest: no   (dry-run first)
```

Expected dry-run:

```bash
uv run python tools/ingest_local.py \
  --profile operational \
  --dir /home/federico/Downloads \
  --domains irs-2025 \
  --exclude "*draft*" \
  --exclude "*old*" \
  --dry-run
```

The dry-run should list every `*.pdf` in the directory except excluded files,
each with a slugified `irs:` style doc id and `domains = ["irs-2025",
"irs:<slug>"]`.

Ingest (when you ask for it):

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile operational \
  --dir /home/federico/Downloads \
  --domains irs-2025 \
  --exclude "*draft*" \
  --exclude "*old*"
```

## Query the whole `irs-2025` corpus

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "When must a taxpayer file Schedule SE?",
    "top_k": 5,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["irs-2025"]
  }'
```

**Assert:** the answer should draw from the IRS PDFs in the operational family.
If only Pub 596 is ingested, the answer is thin but correct; more `irs-2025`
PDFs will expand the corpus.

## Guardrail check

A tax question asked with **only** scientific domains should be out of scope:

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What are the 2025 EIC AGI limits?",
    "top_k": 5,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["synthetic-population"]
  }'
```

**Assert:** the agent should decline or otherwise mark the question as outside
the selected `scientific` family scope.
