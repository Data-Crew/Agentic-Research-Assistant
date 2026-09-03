# Example invocation: Ingest IRS Pub 596 into the operational family

Copy-paste into any agent runner (Cursor CLI, Claude Code, Devin, etc.).  
Process: [`PROMPT.md`](./PROMPT.md) · Acceptance: [`../specs/ingest-profiles/SPEC.md`](../specs/ingest-profiles/SPEC.md)  
Operator guide: [`../../docs/ingestion/local-source.md`](../../docs/ingestion/local-source.md)

This example ingests an IRS publication into the `operational` family. The
operational family has **no Airflow DAG yet** — local PDFs are its current
source. The doc tag `irs:p596-2025` and corpus tag `irs-2025` are distinct: the
corpus tag is a domain inside the same family, not a new family. FAA, when
added, would be another operational domain such as `faa-…`, not a third
`--profile`.

Related: [`EXAMPLE-INVOCATION-SCIENTIFIC-YE-2009.md`](./EXAMPLE-INVOCATION-SCIENTIFIC-YE-2009.md), [`EXAMPLE-INVOCATION-SCIENTIFIC-DIRECTORY.md`](./EXAMPLE-INVOCATION-SCIENTIFIC-DIRECTORY.md), [`EXAMPLE-INVOCATION-OPERATIONAL-DIRECTORY.md`](./EXAMPLE-INVOCATION-OPERATIONAL-DIRECTORY.md)

---

## Single PDF into `irs-2025`

```text
Follow agentic-playbooks/ingest-profiles/PROMPT.md and satisfy
agentic-playbooks/specs/ingest-profiles/SPEC.md to add one local PDF to the
operational profile family.

PDF path: data/ingest_pdfs/operational/p596.pdf
Profile: operational
Domains: irs-2025
Doc id: irs:p596-2025
Ingest: no   (dry-run first)
```

Expected dry-run. Note that operational PDFs may exceed the default page limit,
so the dry-run also confirms the family-appropriate default (`max-pages` should
be at least 50):

```bash
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf data/ingest_pdfs/operational/p596.pdf \
  --domains irs-2025 \
  --doc-id irs:p596-2025 \
  --dry-run
```

Ingest (when you ask for it):

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf data/ingest_pdfs/operational/p596.pdf \
  --domains irs-2025 \
  --doc-id irs:p596-2025
```

Tags will be `irs-2025` **and** `irs:p596-2025`.

Verify the row:

```bash
uv run python tools/inspect_db.py --arxiv-id irs:p596-2025
```

## Query only that document

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What are the EIC qualifying child tests in Chapter 1?",
    "top_k": 5,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["irs:p596-2025"]
  }'
```

**Assert:** the answer should come from Pub 596 and stay within the operational
family guardrail.

## Query the whole `irs-2025` corpus

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What are the 2025 EIC AGI limits for married filing jointly?",
    "top_k": 5,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["irs-2025"]
  }'
```

**Assert:** the answer may include Pub 596 plus any other `irs-2025` PDFs
already ingested; union semantics apply to `domains`.
