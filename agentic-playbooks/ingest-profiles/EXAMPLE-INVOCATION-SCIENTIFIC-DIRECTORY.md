# Example invocation: Ingest a scientific directory with include/exclude

Copy-paste into any agent runner (Cursor CLI, Claude Code, Devin, etc.).  
Process: [`PROMPT.md`](./PROMPT.md) · Acceptance: [`../specs/ingest-profiles/SPEC.md`](../specs/ingest-profiles/SPEC.md)  
Operator guide: [`../../docs/ingestion/local-source.md`](../../docs/ingestion/local-source.md)

This example ingests only the Ye 2009 PDF from a directory, using `--include`.
The `scientific` family keeps its Airflow arXiv DAG unchanged; local PDFs are an
optional extra source.

Related: [`EXAMPLE-INVOCATION-SCIENTIFIC-YE-2009.md`](./EXAMPLE-INVOCATION-SCIENTIFIC-YE-2009.md), [`EXAMPLE-INVOCATION-OPERATIONAL-IRS.md`](./EXAMPLE-INVOCATION-OPERATIONAL-IRS.md), [`EXAMPLE-INVOCATION-OPERATIONAL-DIRECTORY.md`](./EXAMPLE-INVOCATION-OPERATIONAL-DIRECTORY.md)

---

## Directory ingest with `--include`

```text
Follow agentic-playbooks/ingest-profiles/PROMPT.md and satisfy
agentic-playbooks/specs/ingest-profiles/SPEC.md to add one PDF from a local
directory to the scientific profile family.

Directory: /home/federico/Downloads
Include: Methodology_to_match_distributions_of_both_househo.pdf
Profile: scientific
Domains: synthetic-population
Ingest: no   (dry-run first)
```

Expected dry-run:

```bash
uv run python tools/ingest_local.py \
  --profile scientific \
  --dir /home/federico/Downloads \
  --include Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --dry-run
```

The dry-run should list exactly the matched PDF, with a slugified doc id and
domains `synthetic-population` plus the slug.

Ingest (when you ask for it):

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile scientific \
  --dir /home/federico/Downloads \
  --include Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population
```

## Optional manifest version

```text
Use this manifest if you prefer to keep the selection in a file:

agentic-playbooks/ingest-profiles/manifests/synthetic-population-local.yaml

profile: scientific
domains: [synthetic-population]
include:
  - Methodology_to_match_distributions_of_both_househo.pdf
exclude:
  - "*draft*"
```

Then dry-run with the manifest:

```bash
uv run python tools/ingest_local.py \
  --manifest agentic-playbooks/ingest-profiles/manifests/synthetic-population-local.yaml \
  --dir /home/federico/Downloads \
  --dry-run
```

## After ingest: query the corpus

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What does this paper say IPF cannot control?",
    "top_k": 5,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["synthetic-population"]
  }'
```

**Assert:** the answer uses Ye 2009 and any other `synthetic-population` papers
in the index; missing additional papers is not a bug at this stage.
