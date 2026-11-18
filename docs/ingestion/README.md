# Ingest profiles

How documents enter the RAG corpus and which **profile family** they belong to.

This is the operator guide that pairs with `tools/ingest_local.py` and the
`ingest-profiles` agentic playbook. If you only want to search, start with
[`example-queries.md`](./example-queries.md).

## Layout

```text
docs/ingestion/
├── README.md           ← this file (families, shared index, extension)
├── profiles.md         ← scientific vs operational; IRS then FAA; new family
├── local-source.md     ← CLI into a profile; Ye + Pub 596 checklist
└── example-queries.md  ← copy-paste curls by family and tag
```

## Families vs domains

A **profile family** is how a class of documents is parsed, tagged, guarded, and
queried. A **domain** is a niche inside that family — a subdirectory of the
family directory.

| Family | What | Sources today | Example domains |
|---|---|---|---|
| `scientific` | Research literature for methods / algorithms | Airflow arXiv DAG **and** family directory (`data/ingest_pdfs/scientific/<domain>/`) | `cs-ai`, `synthetic-population`, `knowledge-graphs` |
| `operational` | Manuals, forms, instructions, technical publications | Family directory (`data/ingest_pdfs/operational/<domain>/`) + manual CLI | `irs-2025`, later `faa-…` |

FAA is **not** a third family. It is another **domain inside `operational`**
with a tag such as `faa-…`.

## Where local documents live

Local documents for the directory DAG live under:

```text
data/ingest_pdfs/<profile>/<domain>/<file>
```

- `<profile>` = family (`scientific`, `operational`)
- `<domain>` = the niche tag — just create the subdirectory
- extensions: `.pdf`, `.md`, `.yaml`, `.yml`

The `family_directory_ingestion` Airflow DAG (Mon & Thu 07:00 UTC) walks this
tree, detects changes by content sha256 stored in Postgres
(`papers.content_hash` / `papers.source_path`), and only parses + indexes what
is new or revised. Files directly under `data/ingest_pdfs/<profile>/` (the
old flat layout) are **not** read — move them into a `<domain>/` subdirectory.
Doc-id overrides live in `config/ingest_ids.yaml` (see
[`local-source.md`](./local-source.md#doc-ids-configingest_idsyaml)).

`tools/ingest_local.py` remains the manual path for a one-off file anywhere on
disk; it shares the same parsing/indexing code
(`src/services/ingestion/local.py`). The two scheduled flows and the
`docker compose run --rm ingest …` command that creates a container, runs the
script, and deletes it are in
[`../airflow-dag/README.md`](../airflow-dag/README.md).

## Shared index, `domains` scoping

One OpenSearch index. `domains` is an OR/union filter on `AskRequest` and
`/hybrid-search/`:

```bash
curl -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "IPU census household attributes",
    "size": 5,
    "use_hybrid": true,
    "domains": ["synthetic-population"]
  }'
```

- Domain tag → all documents in that niche (arXiv + local)
- Doc tag → that single file only
- Omit `domains` → the entire mixed index

Every locally ingested file is **dual-tagged**: one domain tag and one doc tag.

| PDF | Family | Domain tag | Doc tag |
|---|---|---|---|
| Ye 2009 IPU | `scientific` | `synthetic-population` | `ye-2009-ipu` |
| Pub 596 | `operational` | `irs-2025` | `irs:p596-2025` |

## Extensibility

- **Inward:** add more domains to a family = create
  `data/ingest_pdfs/<profile>/<new-domain>/` and drop files in. Add a family =
  create `data/ingest_pdfs/<new-profile>/` and list it in
  `FAMILY_DIRECTORY_PROFILES` (`src/services/ingestion/local.py`) — same DAG,
  same index.
- **Outward:** add a new `--profile` only when the document shape, chunking, or guardrail no longer fits `scientific` or `operational`.

Growing inward does **not** require new FastAPI apps, new indexes, or a new
pipeline.

## Next steps

- Choose or extend a profile: [`profiles.md`](./profiles.md)
- Ingest a local PDF: [`local-source.md`](./local-source.md)
- Query by family and tag: [`example-queries.md`](./example-queries.md)
