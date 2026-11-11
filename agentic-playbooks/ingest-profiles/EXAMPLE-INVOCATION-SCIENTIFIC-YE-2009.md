# Example invocation: Ingest Ye 2009 into the scientific family

Copy-paste into any agent runner (Cursor CLI, Claude Code, Devin, etc.).  
Process: [`PROMPT.md`](./PROMPT.md) · Acceptance: [`../specs/ingest-profiles/SPEC.md`](../specs/ingest-profiles/SPEC.md)  
Operator guide: [`../../docs/ingestion/local-source.md`](../../docs/ingestion/local-source.md)

This example ingests the IPU / synthetic-population seed PDF into the
`scientific` family. The scientific family also keeps its Airflow arXiv DAG
unchanged.

Related: [`EXAMPLE-INVOCATION-SCIENTIFIC-DIRECTORY.md`](./EXAMPLE-INVOCATION-SCIENTIFIC-DIRECTORY.md), [`EXAMPLE-INVOCATION-OPERATIONAL-IRS.md`](./EXAMPLE-INVOCATION-OPERATIONAL-IRS.md), [`EXAMPLE-INVOCATION-OPERATIONAL-DIRECTORY.md`](./EXAMPLE-INVOCATION-OPERATIONAL-DIRECTORY.md)

---

## Single PDF into `synthetic-population`

```text
Follow agentic-playbooks/ingest-profiles/PROMPT.md and satisfy
agentic-playbooks/specs/ingest-profiles/SPEC.md to add one local PDF to the
scientific profile family.

PDF path: data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf
Profile: scientific
Domains: synthetic-population
Doc id: ye-2009-ipu
Ingest: no   (dry-run first)
```

Expected dry-run:

```bash
uv run python tools/ingest_local.py \
  --profile scientific \
  --pdf data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --doc-id ye-2009-ipu \
  --dry-run
```

Ingest (when you ask for it):

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile scientific \
  --pdf data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --doc-id ye-2009-ipu
```

Tags will be `synthetic-population` **and** `ye-2009-ipu`.

Verify the row:

```bash
uv run python tools/inspect_db.py --arxiv-id ye-2009-ipu
```

## Query only that document

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "How does IPU match both household and person attributes?",
    "top_k": 5,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["ye-2009-ipu"]
  }'
```

**Assert:** the answer should cite the Ye 2009 PDF and not stray outside the paper.

## Query the whole `synthetic-population` corpus

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "When should I use IPU instead of IPF?",
    "top_k": 5,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["synthetic-population"]
  }'
```

**Assert:** the answer may include Ye 2009 plus any arXiv papers already tagged
`synthetic-population`; that is the intended **union** behaviour.
