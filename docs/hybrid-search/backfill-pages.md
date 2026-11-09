# Page backfill

> [!WARNING]
> **Do not run this tool with `--no-dry-run`** until the indexer fix in
> [`../development/decision-log.md`](../development/decision-log.md) (D-003) is
> merged. The indexer deletes a paper's chunks before embedding it; when Jina
> failed during the last run, 240 papers were left with zero chunks (INC-001).
> Recovery of those papers uses a different script (D-004), not this one.

Rebuild page citations for papers that were indexed before the parser stored
`page_start`. A question does not do this. The daily Airflow DAG does not do
this either: it only indexes papers it just stored.

Tool: `tools/backfill_pages.py`.

## What it does

For each paper tagged with the domains you pass:

| `source` | Action |
|---|---|
| `arxiv` and sections have no page | Download the PDF again, parse it, replace that document's chunks |
| `arxiv` and sections already have `page_start` | Skip |
| `local` (IRS, FAA, `ye-2009-ipu`, any `file://` PDF) | Skip and print `re-run ingest_local.py` |

`arxiv_id` stays the document id. `source` is how the file got in: the DAG
writes `arxiv`, `tools/ingest_local.py` writes `local`.

Without `--no-dry-run` the tool only prints the plan. It does not download or
write.

## Run it from the host

`.env` uses the Docker hostname `postgres`. That name resolves inside Compose,
not in a shell on your laptop. Prefix the command with the host URLs. The same
pair is required when you pass `--no-dry-run`, because OpenSearch is `opensearch`
inside Compose.

```bash
export POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db
export OPENSEARCH__HOST=http://localhost:9200
```

Postgres must be published on `localhost:5432` (`docker compose up` already maps it).

## Run it from Docker

The one-shot `ingest` service is already on the Compose network. Its environment
points at `postgres` and `opensearch`, so do not export the `localhost` URLs
above. Start the stack, then replace the command. `src/` and `tools/` are
mounted, so a code change does not need a rebuild.

```bash
docker compose --profile ingest up -d

docker compose run --rm ingest \
  tools/backfill_pages.py --domains synthetic-population
```

`--rm` removes the container when the plan finishes. The same suffix works for
every command below: put `docker compose run --rm ingest` in front of
`tools/backfill_pages.py` and drop the `uv run python`.

```bash
docker compose run --rm ingest \
  tools/backfill_pages.py \
  --domains synthetic-population \
  --domains knowledge-graphs \
  --domains graph-traversal
```

```bash
docker compose run --rm ingest \
  tools/backfill_pages.py \
  --domains synthetic-population \
  --domains knowledge-graphs \
  --domains graph-traversal \
  --no-dry-run \
  --index-delay 2
```

```bash
docker compose run --rm ingest \
  tools/backfill_pages.py --domains cs-ai --limit 20 --no-dry-run --index-delay 2
```

A real run downloads PDFs from arXiv and calls Jina from inside that container,
so the machine needs outbound network and `JINA_API_KEY` in `.env`.

## Commands

### See the plan for one domain

Prints each paper: `reparse`, `skip_local`, or `skip_has_pages`. Writes nothing.

```bash
uv run python tools/backfill_pages.py --domains synthetic-population
```

### See the plan for the three small niches

Same dry-run, one list. These are the domains in
[`../agentic-rag/example-queries.md`](../agentic-rag/example-queries.md).

```bash
uv run python tools/backfill_pages.py \
  --domains synthetic-population \
  --domains knowledge-graphs \
  --domains graph-traversal
```

### Rebuild those niches

Downloads, reparses, and replaces chunks. `--index-delay` waits between papers
so the Jina embedding calls are not burst. `--max-pages` defaults to 200 for
this tool: the API ceiling is 50, and a longer PDF used to abort the whole run.
A paper that still fails is skipped; the rest continue.

```bash
uv run python tools/backfill_pages.py \
  --domains synthetic-population \
  --domains knowledge-graphs \
  --domains graph-traversal \
  --no-dry-run \
  --index-delay 2
```

### Rebuild a slice of `cs-ai`

`cs-ai` is the large corpus. `--limit` caps how many `reparse` rows run. Skips
do not count toward the limit.

```bash
uv run python tools/backfill_pages.py --domains cs-ai --limit 20
```

```bash
uv run python tools/backfill_pages.py \
  --domains cs-ai --limit 20 --no-dry-run --index-delay 2
```

## After a real run

Ask one question from [`../agentic-rag/example-queries.md`](../agentic-rag/example-queries.md)
with the same `domains`. `citations` should include `page_start`. Chunks that
were not reparsed stay out of `citations`.

## Local PDFs

The dry-run lists them. Upload each one again with `tools/ingest_local.py`
(see [`../ingestion/local-source.md`](../ingestion/local-source.md)):

- `ye-2009-ipu`
- IRS PDFs such as `irs:p596-2025`
- FAA PDFs

Do not point this tool at those files. It will not fetch them from arXiv.
