# Notebooks

Three short concept notebooks. Each opens with the question it answers and
links the doc that covers everything else. They demonstrate shapes the API
hides — they are not endpoint tours, and none of them is a health check.

**Rule:** if the question is answered by `curl`, Dev Tools, or `psql`, it does
not get a notebook. Endpoint examples live in `docs/**/example-queries.md`;
raw index queries live in `docs/hybrid-search/opensearch-queries.md`.

## How they bootstrap

Every notebook's first cell finds the repo root by walking up from the kernel
cwd until it sees `compose.yml`, then `os.chdir`s there and puts it on
`sys.path` — so Jupyter can start the kernel inside `notebooks/<dir>/` and
`import src` plus relative paths like `data/` still resolve. Run them with
the project environment:

```bash
uv run jupyter notebook notebooks/<dir>/<name>.ipynb
```

The two service notebooks (`chunking_and_embeddings`,
`linear_vs_agentic`) also rewrite the Docker hostnames from `.env`
(`@postgres:`, `http://opensearch:9200`, `http://ollama:11434`, `REDIS__HOST=redis`)
to their `localhost` equivalents before any `src` import — env vars win over
`.env` in pydantic-settings. The Postgres URL is taken from `.env` with only
`@postgres:` swapped for `@localhost:`; credentials stay in `.env`, never in
the notebook. See
[`docs/development/uv-and-docker-compose.md`](../docs/development/uv-and-docker-compose.md)
§3 for the host-vs-container URL table.

## Side effects

Notebooks are **not** read-only by default:

- `docling_toy` is the exception — it parses one local PDF in-process and
  touches nothing external (no Airflow, Postgres, OpenSearch, Jina, or LLM).
- `chunking_and_embeddings` reads Postgres and OpenSearch and never writes to
  OpenSearch or calls Jina unless `CALL_JINA = True` (that flag spends real
  Jina tokens). Caveat: `make_database()` runs `startup()`, which can fill
  still-null `papers.source` values — a one-time backfill of its own column.
- `linear_vs_agentic` calls the LLM (Ollama by default, DGX when configured),
  reads OpenSearch, **writes the answer to the Redis exact-match cache**, and
  sends Langfuse traces when keys are configured. `USE_JINA = False` keeps
  retrieval on BM25 only; set it to `True` to include Jina query embeddings.

| Notebook | Question it answers | Concept shown | Read instead of extending it |
|---|---|---|---|
| [`parsing/docling_toy.ipynb`](parsing/docling_toy.ipynb) | What does the PDF parser hand to the chunker? | Docling → `PdfContent`: sections with page spans and per-block word counts | [`docs/hybrid-search/concepts.md`](../docs/hybrid-search/concepts.md) §2b — how pages reach citations |
| [`retrieval/chunking_and_embeddings.ipynb`](retrieval/chunking_and_embeddings.ipynb) | How does one stored paper become the chunks OpenSearch serves — and what does a Jina vector look like? | `TextChunker` boundaries/overlap, one `embed_passages` call + `last_total_tokens`, optional read-only lexical-vs-kNN check | [`docs/hybrid-search/concepts.md`](../docs/hybrid-search/concepts.md), [`docs/hybrid-search/example-queries.md`](../docs/hybrid-search/example-queries.md) |
| [`rag/linear_vs_agentic.ipynb`](rag/linear_vs_agentic.ipynb) | Why is the second identical `/ask` a Redis hit — and what can the agentic graph do that `/ask` cannot? | Exact-match cache key + in-process LangGraph state/context/conditional edges | [`docs/agentic-rag/concepts.md`](../docs/agentic-rag/concepts.md), [`docs/agentic-rag/langfuse-setup.md`](../docs/agentic-rag/langfuse-setup.md), [`docs/agentic-rag/example-queries.md`](../docs/agentic-rag/example-queries.md) |
