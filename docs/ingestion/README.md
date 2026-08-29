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
queried. A **domain** is a niche inside that family.

| Family | What | Sources today | Example domains |
|---|---|---|---|
| `scientific` | Research literature for methods / algorithms | Airflow arXiv DAG **and** local PDFs | `cs-ai`, `synthetic-population`, `knowledge-graphs` |
| `operational` | Manuals, forms, instructions, technical publications | **Local PDFs only** (DAG later when a continuous feed exists) | `irs-2025`, later `faa-…` |

FAA is **not** a third family. It is another **domain inside `operational`**
with a tag such as `faa-…`.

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

- **Inward:** add more domains to a family (e.g. IRS → FAA inside `operational`; `knowledge-graphs` inside `scientific`).
- **Outward:** add a new `--profile` only when the document shape, chunking, or guardrail no longer fits `scientific` or `operational`.

Growing inward does **not** require new FastAPI apps or new indexes.

## Next steps

- Choose or extend a profile: [`profiles.md`](./profiles.md)
- Ingest a local PDF: [`local-source.md`](./local-source.md)
- Query by family and tag: [`example-queries.md`](./example-queries.md)
