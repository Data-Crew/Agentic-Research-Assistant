#!/usr/bin/env python3
"""Tag existing Postgres papers with corpus domain labels and sync OpenSearch.

Use this to backfill domains after upgrading, e.g. tag synthpop papers already
ingested, or mark untagged daily stream papers as cs-ai.

Examples:

  POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \\
  OPENSEARCH__HOST=http://localhost:9200 \\
  uv run python tools/tag_domains.py \\
    --domain synthetic-population --search "synthetic population" --sync-opensearch

  POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \\
  OPENSEARCH__HOST=http://localhost:9200 \\
  uv run python tools/tag_domains.py --domain cs-ai --untagged-only --sync-opensearch
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import or_

from src.db.factory import make_database
from src.models.paper import Paper
from src.repositories.paper import PaperRepository
from src.services.arxiv.domains import normalize_domains
from src.services.opensearch.factory import make_opensearch_client

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("tag_domains")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Tag papers with corpus domain labels")
    parser.add_argument("--domain", required=True, help="Domain tag to add (e.g. synthetic-population, cs-ai)")
    parser.add_argument("--search", default=None, help="ILIKE filter on title/abstract")
    parser.add_argument("--arxiv-id", action="append", default=[], help="Tag specific arXiv id(s); repeatable")
    parser.add_argument(
        "--untagged-only",
        action="store_true",
        help="Only papers whose domains list is empty/null",
    )
    parser.add_argument("--limit", type=int, default=500, help="Max papers to tag")
    parser.add_argument(
        "--reindex",
        action="store_true",
        help="Full re-embed + reindex tagged papers (slow; use if chunks missing)",
    )
    parser.add_argument(
        "--sync-opensearch",
        action="store_true",
        help="Patch domains on existing OpenSearch chunks via update_by_query (fast; no re-embed)",
    )
    parser.add_argument("--index-delay", type=float, default=1.5, help="Delay between reindex embeddings")
    parser.add_argument("--dry-run", action="store_true", help="List matches without writing")
    return parser.parse_args()


def sync_domains_in_opensearch(arxiv_id: str, domains: list[str]) -> dict:
    """Update domains field on existing chunks without regenerating embeddings."""
    client = make_opensearch_client()
    client.setup_indices(force=False)
    try:
        response = client.client.update_by_query(
            index=client.index_name,
            body={
                "script": {
                    "lang": "painless",
                    "source": "ctx._source.domains = params.domains;",
                    "params": {"domains": domains},
                },
                "query": {"term": {"arxiv_id": arxiv_id}},
            },
            refresh=True,
            conflicts="proceed",
        )
        return {"chunks_updated": int(response.get("updated", 0)), "errors": 0}
    except Exception as exc:  # noqa: BLE001
        logger.error("OpenSearch sync failed for %s: %s", arxiv_id, exc)
        return {"chunks_updated": 0, "errors": 1}


def main() -> None:
    args = parse_args()
    domain = normalize_domains([args.domain])
    if not domain:
        raise SystemExit("--domain must be a non-empty tag")
    tag = domain[0]

    database = make_database()
    with database.get_session() as session:
        query = session.query(Paper)
        if args.arxiv_id:
            query = query.filter(Paper.arxiv_id.in_(args.arxiv_id))
        if args.search:
            pattern = f"%{args.search}%"
            query = query.filter(or_(Paper.title.ilike(pattern), Paper.abstract.ilike(pattern)))

        papers = query.order_by(Paper.published_date.desc()).limit(args.limit).all()
        if args.untagged_only:
            papers = [p for p in papers if not (p.domains or [])]
        logger.info("Matched %s paper(s) for domain=%s", len(papers), tag)
        for paper in papers:
            print(f"- {paper.arxiv_id}: {paper.title} | domains={paper.domains}")

        if args.dry_run or not papers:
            return

        repo = PaperRepository(session)
        tagged: list[tuple[str, list[str]]] = []
        for paper in papers:
            paper.domains = repo._merge_domains(paper.domains, [tag])
            tagged.append((paper.arxiv_id, list(paper.domains or [])))
        session.commit()
        logger.info("Tagged %s paper(s) with %s", len(tagged), tag)

    if args.sync_opensearch and tagged:
        for arxiv_id, domains in tagged:
            stats = sync_domains_in_opensearch(arxiv_id, domains)
            logger.info("Synced %s -> %s", arxiv_id, stats)

    if args.reindex and tagged:
        sys.path.insert(0, str(PROJECT_ROOT / "tools"))
        import extend_domain  # noqa: E402 — sibling CLI module

        opensearch_client = make_opensearch_client()
        opensearch_client.setup_indices(force=False)
        ids = [arxiv_id for arxiv_id, _ in tagged]
        stats = asyncio.run(extend_domain.index_papers_by_arxiv_ids(ids, index_delay=args.index_delay))
        logger.info("Reindex complete: %s", stats)


if __name__ == "__main__":
    main()
