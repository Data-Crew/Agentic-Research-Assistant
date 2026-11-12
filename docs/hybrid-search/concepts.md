# Hybrid search concepts

How hybrid search works **in this Paper Curator stack** — enough to reason about
Swagger results without reading every Python file first.

**Operational examples (do not duplicate here):**

| Need | Doc |
|---|---|
| Paste-ready `/hybrid-search/` JSON | [`example-queries.md`](./example-queries.md) |
| Raw OpenSearch Dev Tools recipes | [`opensearch-queries.md`](./opensearch-queries.md) |
| Architecture overview | [`paper-curator-guide.md`](../paper-curator-guide.md) |
| Niche corpus tags | [`guide.md`](../domain-extension/guide.md) |

---

## 1. Data path (ingest → index → query)

```text
data/ingest_pdfs/<profile>/<domain>/   (local PDFs)
arXiv API
   │
   ├─ Airflow DAG arxiv_paper_ingestion   (daily cs.AI stream, domain tag cs-ai)
   ├─ Airflow DAG family_directory_ingestion  (local files, domain = subdir)
   └─ tools/extend_domain.py              (playbook backfill, domain tag = playbook id)
   │
   ▼
PostgreSQL (papers: metadata, raw_text, domains, …)
   │
   ▼
Chunk (≈600 words, overlap) + Jina embed (1024-d)
   │
   ▼
OpenSearch index: arxiv-papers-chunks
   │
   ▼
FastAPI  POST /api/v1/hybrid-search/   (chunks only)
         POST /api/v1/ask | /stream | /ask-agentic   (retrieve → LLM)
```

| Stage | What happens | Primary code |
|---|---|---|
| Fetch + PDF parse | arXiv metadata or local file + Docling text → Postgres | `airflow/dags/arxiv_ingestion/fetching.py`, `airflow/dags/family_directory_ingestion.py`, `src/services/metadata_fetcher.py` |
| Domain tags | `domains` JSON on paper (e.g. `cs-ai`, `knowledge-graphs`) | `src/services/arxiv/domains.py`, repositories |
| Chunk + embed | Split text; call Jina; write knn vectors | indexing service used by `index_papers_hybrid` |
| Index | Documents in `arxiv-papers-chunks` | `src/services/opensearch/index_config_hybrid.py` |
| Query | BM25 and/or kNN + optional filters | `OpenSearchClient.search_unified` |

Pipeline narrative: [`concepts.md`](../airflow-dag/concepts.md).

---

## 2. What is a chunk?

A **chunk** is a contiguous slice of a paper’s text (plus paper-level metadata
copied onto each slice: `arxiv_id`, `title`, `categories`, `domains`, …).

| Why chunks? | Why not whole papers? |
|---|---|
| Retrieval returns the *passage* that matched | A full PDF is too long for scoring + LLM context |
| Embeddings stay coherent | One vector for a whole paper dilutes meaning |
| `top_k` / `size` means “top passages” | You still cite via `arxiv_id` / PDF URL |

Hits from hybrid search and RAG retrieval are **chunk documents**, not paper
rows. Multiple hits can share one `arxiv_id`.

### Chunking parameters

Defaults come from `CHUNKING__*` in `.env` (see `.env.example`), read into
`ChunkingSettings` and passed to `TextChunker`
(`src/services/indexing/text_chunker.py`):

| Setting | Default | Meaning |
|---|---|---|
| `chunk_size` | 600 | Target words per chunk |
| `overlap_size` | 100 | Words repeated at each chunk boundary |
| `min_chunk_size` | 100 | Texts shorter than this are returned as one chunk, not windowed |

`chunk_paper` prefers **section-based** chunking whenever the paper has
parsed `sections`; the thresholds are literals in `text_chunker.py`, not
settings: a section under 100 words is merged with neighbors, 100–800 words
becomes one chunk, and over 800 words is split on word boundaries with the
`overlap_size` overlap. `ChunkingSettings.section_based` exists but
`TextChunker` never reads it — passing `sections` is what switches the mode.
Without sections it falls back to plain word-window chunking. Each
chunk records `chunk_index`, `section_title`, `word_count`,
`overlap_with_previous`/`overlap_with_next`, and a narrowed `page_start`/
`page_end` from the section's per-block page spans (see §2b).

The walk over one real paper — boundaries, overlap, and a Jina vector — is in
[`../../notebooks/retrieval/chunking_and_embeddings.ipynb`](../../notebooks/retrieval/chunking_and_embeddings.ipynb).

---

## 2b. Citing a chunk

Every retrieved chunk is addressable on its own. `POST /hybrid-search/` returns
these fields on each hit, and `/ask` and `/ask-agentic` return a `citations`
array with **one entry per chunk used** — not one per document, so two passages
from the same paper cite separately:

| Field | Meaning |
|---|---|
| `arxiv_id` | Document id (arXiv id, or `irs:…` for operational sources) |
| `title` | Document title |
| `section` | Section heading; empty string when the chunk has no heading |
| `page_start` / `page_end` | 1-based page range of the passage; equal for a single page |
| `snippet` | The chunk text, truncated |
| `pdf_url` | Link to the source PDF |
| `score` | Retrieval score of that chunk |

`sources` is unchanged: still the de-duplicated list of document URLs. Section
and page also go into the context the LLM sees, so an answer can name them.

Pages come from Docling's per-element **provenance** (`prov[].page_no`, 1-based)
at parse time, land on `PaperSection`, and are carried onto each chunk. When a
section is split by words, each piece gets the pages of the blocks it is made
of; if that cannot be narrowed, it inherits the section's range.

> **Already-indexed chunks have no page.** The page fields were added to the
> chunk mapping later, and `setup_indices` adds them to an existing index, but
> it cannot backfill values. A document only gains `page_start` / `page_end`
> when its PDF is parsed again. Until then its chunks are left out of `citations`
> (the answer itself is unaffected) and a warning naming the document is logged.
> A question does not trigger that parse.
>
> arXiv papers (`source=arxiv`) in a domain are rebuilt with
> [`backfill-pages.md`](./backfill-pages.md) (`tools/backfill_pages.py`, dry-run
> unless `--no-dry-run`). From the host, point Postgres and OpenSearch at
> `localhost` — `.env` uses the Docker hostnames `postgres` and `opensearch`.
> Local uploads (`source=local`: IRS, FAA, `ye-2009-ipu`) are skipped there;
> upload them again with `tools/ingest_local.py`.
>
> Operational PDFs also need `PDF_PARSER__MAX_PAGES` at **50 or more**: at the
> old default of 30 a longer publication was skipped whole, so it had no chunks
> to cite in the first place.

---

## 3. BM25 vs dense vectors

| | BM25 (keyword) | Dense / vector (Jina) |
|---|---|---|
| Matches | Token overlap, IDF, field boosts | Semantic similarity in embedding space |
| Strengths | Exact terms, acronyms, rare jargon | Paraphrase, “same idea, different words” |
| Failure modes | Synonyms / reworded questions miss | Soft matches across niches; noisy neighbors |
| When it shines | `"iterative proportional updating"`, `R-GCN` | “How can you turn a network into a knowledge graph?” |

**Hybrid** runs both and fuses ranks so you get keyword precision *and*
paraphrase recall. Toggle with `use_hybrid` on the API.

---

## 4. How hybrid fusion works here

Conceptually:

1. Build a **BM25** query over chunk/title/abstract fields (`QueryBuilder`,
   `search_chunks=True`).
2. Build a **kNN** query on the `embedding` field (same filters as BM25).
3. Wrap both in OpenSearch `hybrid.queries`.
4. Execute with search pipeline **`hybrid-rrf-pipeline`** (Reciprocal Rank Fusion).

RRF combines ranks (not raw scores): roughly \(\frac{1}{k + \mathrm{rank}}\) with
`rank_constant` **60** in this repo.

| Piece | Location |
|---|---|
| Index mapping + knn settings | `src/services/opensearch/index_config_hybrid.py` (`ARXIV_PAPERS_CHUNKS_MAPPING`) |
| RRF pipeline definition | same file → `HYBRID_RRF_PIPELINE` |
| BM25 body builder | `src/services/opensearch/query_builder.py` |
| Unified entry + native hybrid | `src/services/opensearch/client.py` → `search_unified`, `_search_hybrid_native` |
| Create index/pipeline at startup / Airflow setup | `OpenSearchClient.setup_indices` |

If `use_hybrid` is false **or** the query embedding is missing, search falls back
to BM25 only (`search_mode` reflects that).

---

## 5. Query-time vs index-time embeddings

| When | What | Who |
|---|---|---|
| **Index-time** | Each chunk gets a Jina vector stored in `embedding` | Airflow `index_papers_hybrid` / extend_domain indexing |
| **Query-time** | User query → one Jina vector for kNN | API path when `use_hybrid=true` (`JinaEmbeddingsClient.embed_query`) |

Same embedding model family must be used on both sides (mapping: **1024** dims,
Jina v3). Changing models without re-embedding the index breaks vector search.

---

## 6. Request filters

Shared ideas across `/hybrid-search/`, `/ask`, `/ask-agentic`:

| Field | Effect |
|---|---|
| `use_hybrid` | `true` → BM25 + kNN + RRF; `false` → BM25 only |
| `categories` | Filter on arXiv categories (`keyword` field) |
| `domains` | Filter on corpus niche tags written at ingest (`cs-ai`, playbook ids) |
| `size` / `top_k` | How many chunks to return (hybrid-search vs ask) |

Omit `domains` → search the **entire mixed** index (niches can collide). See
[`guide.md`](../domain-extension/guide.md) § Isolate search by domain.

Agentic RAG uses the **same** `search_unified` filters via
`src/services/agents/retrieval.py` — see [`concepts.md`](../agentic-rag/concepts.md).

---

## 7. API vs OpenSearch Dev Tools

| Surface | Best for |
|---|---|
| **Swagger** `POST /api/v1/hybrid-search/` | Product contract: filters, `search_mode`, highlights |
| **Dashboards Dev Tools** | Index health, raw DSL, RRF pipeline debugging |

Paste JSON → [`example-queries.md`](./example-queries.md).  
Console recipes → [`opensearch-queries.md`](./opensearch-queries.md).

---

## 8. End-to-end query flow

```mermaid
flowchart LR
  U[User query] --> API[FastAPI]
  API -->|use_hybrid| Emb[Jina embed_query]
  API --> OS[OpenSearch arxiv-papers-chunks]
  Emb -->|kNN query| OS
  API -->|BM25 query| OS
  OS -->|RRF hybrid-rrf-pipeline| Hits[Ranked chunks]
  Hits -->|optional| Ask["/ask or /ask-agentic"]
  Hits -->|hybrid-search only| Out[JSON hits]
  Ask --> LLM[Ollama answer]
```

After retrieval looks right in hybrid-search, promote the same `domains` + question
to `/ask` or `/ask-agentic` ([`example-queries.md`](../linear-rag/example-queries.md),
[`example-queries.md`](../agentic-rag/example-queries.md)).
