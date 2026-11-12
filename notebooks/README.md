# Notebooks

Three short concept notebooks. Each opens with the question it answers and
links the doc that covers everything else. They demonstrate shapes the API
hides — they are not endpoint tours, and none of them is a health check.

**Rule:** if the question is answered by `curl`, Dev Tools, or `psql`, it does
not get a notebook. Endpoint examples live in `docs/**/example-queries.md`;
raw index queries live in `docs/hybrid-search/opensearch-queries.md`.

Run from the repo root with the project environment:

```bash
uv run jupyter notebook notebooks/<dir>/<name>.ipynb
```

| Notebook | Question it answers | Concept shown | Read instead of extending it |
|---|---|---|---|
| [`parsing/docling_toy.ipynb`](parsing/docling_toy.ipynb) | What does the PDF parser hand to the chunker? | Docling → `PdfContent`: sections with page spans and per-block word counts | [`docs/hybrid-search/concepts.md`](../docs/hybrid-search/concepts.md) §2b — how pages reach citations |
| [`retrieval/chunking_and_embeddings.ipynb`](retrieval/chunking_and_embeddings.ipynb) | How does one stored paper become the chunks OpenSearch serves — and what does a Jina vector look like? | `TextChunker` boundaries/overlap, one `embed_passages` call + `last_total_tokens`, optional read-only lexical-vs-kNN check | [`docs/hybrid-search/concepts.md`](../docs/hybrid-search/concepts.md), [`docs/hybrid-search/example-queries.md`](../docs/hybrid-search/example-queries.md) |
| [`rag/linear_vs_agentic.ipynb`](rag/linear_vs_agentic.ipynb) | Why is the second identical `/ask` a Redis hit — and what can the agentic graph do that `/ask` cannot? | Exact-match cache key + in-process LangGraph state/context/conditional edges | [`docs/agentic-rag/concepts.md`](../docs/agentic-rag/concepts.md), [`docs/agentic-rag/langfuse-setup.md`](../docs/agentic-rag/langfuse-setup.md), [`docs/agentic-rag/example-queries.md`](../docs/agentic-rag/example-queries.md) |

Notes:

- `chunking_and_embeddings` reads Postgres and OpenSearch **read-only** — it
  never reindexes, deletes, or bulk-writes. Its live Jina call sits behind
  `CALL_JINA = False` because it spends tokens.
- `linear_vs_agentic` runs the real services in-process (no HTTP). Running its
  cells calls the configured LLM — Ollama by default, DGX when configured —
  and OpenSearch.
