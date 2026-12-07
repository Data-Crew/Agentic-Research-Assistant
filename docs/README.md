# Paper Curator — documentation index

Start with [`paper-curator-guide.md`](./paper-curator-guide.md) (architecture +
Swagger walkthrough). Agents and new sessions: read
[`../AGENTS.md`](../AGENTS.md), then
[`development/decision-log.md`](./development/decision-log.md) for the current
state, what's pending and what must not be run. Specialized docs are grouped by topic:

```text
docs/
├── paper-curator-guide.md          ← entry point (stays at root)
├── development/
│   ├── decision-log.md             ← state, pending, do-not-run, history, decisions (read first)
│   ├── uv-and-docker-compose.md    ← UV vs Docker Compose (host vs container)
│   └── dgx-backend.md              ← generate on the DGX, or back on Ollama
├── hybrid-search/
│   ├── concepts.md
│   ├── backfill-pages.md          ← re-parse arXiv papers so citations have a page
│   ├── example-queries.md
│   └── opensearch-queries.md
├── linear-rag/                     ← POST /ask and /stream
│   ├── concepts.md
│   └── example-queries.md
├── agentic-rag/                    ← POST /ask-agentic (+ /stream) + /feedback
│   ├── concepts.md
│   ├── example-queries.md
│   └── feedback-example-queries.md
├── airflow-dag/
│   ├── README.md                   ← the two DAGs + ingest one file now
│   ├── concepts.md                 ← pipeline explained
│   └── debugging.md                ← ops / troubleshooting
├── domain-extension/
│   ├── README.md                   ← index
│   └── guide.md                    ← operator guide
└── ingestion/
    ├── README.md                   ← profile families, shared index
    ├── profiles.md                 ← scientific vs operational
    ├── local-source.md             ← local PDF CLI
    └── example-queries.md          ← curls by family and tag
```

|| Topic | Concepts | Examples / ops |
|---|---|---|---|
|| **Development (UV + Compose)** | [`development/uv-and-docker-compose.md`](./development/uv-and-docker-compose.md) | — |
|| **Generation backends (Ollama / DGX)** | [`development/dgx-backend.md`](./development/dgx-backend.md) | — |
|| Hybrid search | [`hybrid-search/concepts.md`](./hybrid-search/concepts.md) | [`example-queries.md`](./hybrid-search/example-queries.md), [`opensearch-queries.md`](./hybrid-search/opensearch-queries.md), [`backfill-pages.md`](./hybrid-search/backfill-pages.md) |
|| Linear RAG | [`linear-rag/concepts.md`](./linear-rag/concepts.md) | [`example-queries.md`](./linear-rag/example-queries.md) |
|| Agentic RAG | [`agentic-rag/concepts.md`](./agentic-rag/concepts.md) | [`example-queries.md`](./agentic-rag/example-queries.md), [`feedback-example-queries.md`](./agentic-rag/feedback-example-queries.md) |
|| Gradio demo | — | [`gradio-demo.md`](./gradio-demo.md) |
|| Concept notebooks | — | [`../notebooks/README.md`](../notebooks/README.md) |
|| Airflow DAG | [`airflow-dag/README.md`](./airflow-dag/README.md) (the two flows + one-shot ingest); [`concepts.md`](./airflow-dag/concepts.md) (task by task) | [`debugging.md`](./airflow-dag/debugging.md) |
|| Domain extension | — | [`domain-extension/guide.md`](./domain-extension/guide.md) |
|| Ingest profiles | [`ingestion/profiles.md`](./ingestion/profiles.md) | [`ingestion/local-source.md`](./ingestion/local-source.md), [`ingestion/example-queries.md`](./ingestion/example-queries.md) |
