# OpenSearch Query Reference

Concepts (hybrid BM25 + vectors + RRF): [`concepts.md`](./concepts.md).

Reference guide for exploring and querying the `arxiv-papers-chunks` index.

**How to run these:** open Dashboards Dev Tools at
<http://localhost:5601/app/dev_tools#/console> and paste each block into the
console — each one is a complete request (`GET`/`POST` + body). These are
operational recipes for the index itself; do not run them from a notebook
(notebooks demonstrate concepts, not endpoint tours). For the product-level
contract use Swagger `POST /api/v1/hybrid-search/` instead — see
[`example-queries.md`](./example-queries.md).

---

## Index Overview

| Index | Purpose |
|-------|---------|
| `arxiv-papers-chunks` | Main hybrid index — chunks with BM25 text fields + 1024-dim Jina v3 embeddings |

**Key fields:**
| Field | Type | Description |
|-------|------|-------------|
| `arxiv_id` | keyword | arXiv paper ID (e.g. `2606.03927v1`) |
| `chunk_id` | keyword | Unique chunk ID |
| `chunk_index` | integer | Position of chunk within the paper |
| `chunk_text` | text | Actual text content of the chunk |
| `chunk_word_count` | integer | Word count of the chunk |
| `title` | text | Paper title |
| `abstract` | text | Paper abstract |
| `authors` | text | Paper authors |
| `categories` | keyword | arXiv categories (e.g. `cs.AI`) |
| `section_title` | keyword | Section the chunk came from |
| `published_date` | date | Publication date |
| `embedding` | knn_vector | 1024-dim Jina v3 embedding (excluded from results by default) |

---

## 1. Health & Stats

### Count total chunks
```
GET /arxiv-papers-chunks/_count
```

### List all indices
```
GET /_cat/indices?v
```

### Index health and size
```
GET /_cat/indices/arxiv-papers-chunks?v&h=index,health,status,docs.count,store.size
```

### Index mapping (field definitions)
```
GET /arxiv-papers-chunks/_mapping
```

### Count unique papers indexed
```
GET /arxiv-papers-chunks/_search
{
  "size": 0,
  "aggs": {
    "unique_papers": {
      "cardinality": { "field": "arxiv_id" }
    }
  }
}
```

### Average chunks per paper
```
GET /arxiv-papers-chunks/_search
{
  "size": 0,
  "aggs": {
    "unique_papers": {
      "cardinality": { "field": "arxiv_id" }
    },
    "chunks_per_paper": {
      "terms": {
        "field": "arxiv_id",
        "size": 100
      },
      "aggs": {
        "chunk_count": { "value_count": { "field": "chunk_id" } }
      }
    }
  }
}
```

### Search pipeline status (hybrid RRF)
```
GET /_search/pipeline/hybrid-rrf-pipeline
```

---

## 2. Browsing Data

### View one chunk (any)
```
GET /arxiv-papers-chunks/_search
{
  "size": 1,
  "_source": ["arxiv_id", "title", "section_title", "chunk_index", "chunk_text", "published_date"]
}
```

### View all chunks of a specific paper
```
GET /arxiv-papers-chunks/_search
{
  "query": {
    "term": { "arxiv_id": "2606.03927v1" }
  },
  "sort": [{ "chunk_index": "asc" }],
  "_source": ["chunk_index", "section_title", "chunk_text", "chunk_word_count"]
}
```

### List all papers indexed (one result per paper)
```
GET /arxiv-papers-chunks/_search
{
  "size": 0,
  "aggs": {
    "papers": {
      "terms": {
        "field": "arxiv_id",
        "size": 50
      },
      "aggs": {
        "title": { "terms": { "field": "title.keyword", "size": 1 } },
        "chunks": { "value_count": { "field": "chunk_id" } }
      }
    }
  }
}
```

### Most recent papers indexed
```
GET /arxiv-papers-chunks/_search
{
  "size": 5,
  "sort": [{ "published_date": "desc" }],
  "_source": ["arxiv_id", "title", "published_date", "categories"],
  "collapse": { "field": "arxiv_id" }
}
```

---

## 3. BM25 Text Search

### Full-text search across chunk_text, title, abstract
```
GET /arxiv-papers-chunks/_search
{
  "query": {
    "multi_match": {
      "query": "large language models reasoning",
      "fields": ["chunk_text^3", "title^2", "abstract^1"],
      "type": "best_fields",
      "fuzziness": "AUTO"
    }
  },
  "size": 5,
  "_source": ["arxiv_id", "title", "chunk_text", "section_title"],
  "highlight": {
    "fields": {
      "chunk_text": { "fragment_size": 150, "number_of_fragments": 2 }
    }
  }
}
```

### Search by title only
```
GET /arxiv-papers-chunks/_search
{
  "query": {
    "match": { "title": "transformer attention mechanism" }
  },
  "size": 5,
  "_source": ["arxiv_id", "title", "chunk_index"],
  "collapse": { "field": "arxiv_id" }
}
```

### Filter by arXiv category
```
GET /arxiv-papers-chunks/_search
{
  "query": {
    "bool": {
      "must": {
        "match": { "chunk_text": "reinforcement learning" }
      },
      "filter": {
        "term": { "categories": "cs.AI" }
      }
    }
  },
  "size": 5,
  "_source": ["arxiv_id", "title", "chunk_text"]
}
```

### Filter by date range
```
GET /arxiv-papers-chunks/_search
{
  "query": {
    "bool": {
      "must": { "match": { "chunk_text": "neural network" } },
      "filter": {
        "range": {
          "published_date": {
            "gte": "2026-06-01",
            "lte": "2026-06-05"
          }
        }
      }
    }
  },
  "size": 5,
  "_source": ["arxiv_id", "title", "published_date", "chunk_text"]
}
```

### Match phrase (exact sequence of words)
```
GET /arxiv-papers-chunks/_search
{
  "query": {
    "match_phrase": {
      "chunk_text": "chain of thought prompting"
    }
  },
  "size": 5,
  "_source": ["arxiv_id", "title", "chunk_text"]
}
```

### Filter by multiple categories (`terms`)
`term` matches one value; `terms` matches any value in the list.
```
GET /arxiv-papers-chunks/_search
{
  "query": {
    "bool": {
      "must": { "match": { "chunk_text": "neural" } },
      "filter": { "terms": { "categories": ["cs.AI", "cs.LG"] } }
    }
  },
  "size": 5,
  "_source": ["arxiv_id", "title", "chunk_text"]
}
```

### Boosting: promote one concept, demote another
`boosting` wraps a positive query; documents matching `negative` get their
score multiplied by `negative_boost` (0–1).
```
GET /arxiv-papers-chunks/_search
{
  "query": {
    "boosting": {
      "positive": { "match": { "chunk_text": "deep learning" } },
      "negative": { "match": { "chunk_text": "survey" } },
      "negative_boost": 0.1
    }
  },
  "size": 5,
  "_source": ["arxiv_id", "title", "chunk_text"]
}
```

### `should` clause + combined sort
`should` clauses add score without requiring a match; sorting by `_score`
first keeps relevance primary and `published_date` breaks ties.
```
GET /arxiv-papers-chunks/_search
{
  "query": {
    "bool": {
      "must": {
        "multi_match": {
          "query": "transformer",
          "fields": ["title^3", "chunk_text"],
          "type": "best_fields"
        }
      },
      "filter": {
        "range": { "published_date": { "gte": "2024-01-01" } }
      },
      "should": [ { "term": { "categories": "cs.AI" } } ]
    }
  },
  "sort": [ "_score", { "published_date": { "order": "desc" } } ],
  "size": 5,
  "_source": ["arxiv_id", "title", "published_date", "chunk_text"]
}
```

---

## 4. Vector (KNN) Search

> Requires an embedding vector. In practice, use the application's `embed_query()` to get the vector. Here's the query structure:

```
GET /arxiv-papers-chunks/_search
{
  "size": 5,
  "query": {
    "knn": {
      "embedding": {
        "vector": [0.021, -0.043, ...],  // 1024-dim Jina v3 vector
        "k": 5
      }
    }
  },
  "_source": ["arxiv_id", "title", "chunk_text", "section_title"]
}
```

---

## 5. Hybrid Search (BM25 + Vector with RRF)

The pipeline `hybrid-rrf-pipeline` combines BM25 and KNN scores using Reciprocal Rank Fusion (RRF) with `rank_constant=60`.

```
GET /arxiv-papers-chunks/_search?search_pipeline=hybrid-rrf-pipeline
{
  "size": 5,
  "query": {
    "hybrid": {
      "queries": [
        {
          "multi_match": {
            "query": "agent planning tool use",
            "fields": ["chunk_text^3", "title^2", "abstract"]
          }
        },
        {
          "knn": {
            "embedding": {
              "vector": [0.021, -0.043, ...],  // 1024-dim vector
              "k": 10
            }
          }
        }
      ]
    }
  },
  "_source": ["arxiv_id", "title", "chunk_text", "section_title"]
}
```

---

## 6. Aggregations & Analytics

### Papers by publication date
```
GET /arxiv-papers-chunks/_search
{
  "size": 0,
  "aggs": {
    "papers_per_day": {
      "date_histogram": {
        "field": "published_date",
        "calendar_interval": "day"
      }
    }
  }
}
```

### Distribution of chunk word counts
```
GET /arxiv-papers-chunks/_search
{
  "size": 0,
  "aggs": {
    "word_count_stats": {
      "stats": { "field": "chunk_word_count" }
    }
  }
}
```

### Most common sections across all papers
```
GET /arxiv-papers-chunks/_search
{
  "size": 0,
  "aggs": {
    "top_sections": {
      "terms": {
        "field": "section_title",
        "size": 20
      }
    }
  }
}
```

---

## 7. Index Management

### Delete all chunks for a specific paper (before re-indexing)
```
POST /arxiv-papers-chunks/_delete_by_query
{
  "query": {
    "term": { "arxiv_id": "2606.03927v1" }
  }
}
```

### Delete all chunks (full reset — use with caution)
```
POST /arxiv-papers-chunks/_delete_by_query
{
  "query": { "match_all": {} }
}
```

### Delete and recreate the index (full reset)
```
DELETE /arxiv-papers-chunks
```
> After deletion, the index is recreated automatically on the next DAG run.

### Force merge (optimize read performance after bulk indexing)
```
POST /arxiv-papers-chunks/_forcemerge?max_num_segments=1
```

---

## 8. Debugging

### Check if a paper was indexed
```
GET /arxiv-papers-chunks/_search
{
  "query": { "term": { "arxiv_id": "2606.03927v1" } },
  "size": 1,
  "_source": ["arxiv_id", "title", "chunk_index"]
}
```

### Check embedding was stored (non-null)
```
GET /arxiv-papers-chunks/_search
{
  "query": {
    "bool": {
      "must_not": { "exists": { "field": "embedding" } }
    }
  },
  "size": 5,
  "_source": ["arxiv_id", "chunk_id"]
}
```

### Explain score for a specific document
```
GET /arxiv-papers-chunks/_explain/<doc_id>
{
  "query": {
    "match": { "chunk_text": "language model" }
  }
}
```

### Validate a query without running it
```
GET /arxiv-papers-chunks/_validate/query?explain
{
  "query": {
    "match": { "chunk_text": "transformer" }
  }
}
```
