#!/usr/bin/env python3
"""Extend the Paper Curator corpus with literature from a domain playbook.

Domain playbooks live in `agentic-playbooks/domain-extension/domains/`.
This tool fetches matching arXiv papers, stores them in Postgres, and indexes
chunks into OpenSearch. See `docs/domain-extension/guide.md`.

Examples (also documented in docs/domain-extension/guide.md):

  # List available domains
  uv run python tools/extend_domain.py --list-playbooks

  # Preview matches (arXiv only; no DB)
  uv run python tools/extend_domain.py \\
    --playbook synthetic-population --max-results 10 --dry-run

  # Full ingest + index from the host laptop
  POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \\
  OPENSEARCH__HOST=http://localhost:9200 \\
  uv run python tools/extend_domain.py \\
    --playbook synthetic-population --max-results 10 --index-delay 2

  # Ad-hoc query without a playbook file
  uv run python tools/extend_domain.py \\
    --query 'all:"graph neural networks" OR all:GNN' --max-results 10 --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.db.factory import make_database
from src.services.arxiv.domain_query import list_playbooks, load_playbook
from src.services.arxiv.domains import normalize_domains
from src.services.arxiv.factory import make_arxiv_client
from src.services.indexing.factory import make_hybrid_indexing_service
from src.services.metadata_fetcher import MetadataFetcher
from src.services.opensearch.factory import make_opensearch_client
from src.services.pdf_parser.factory import make_pdf_parser_service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("extend_domain")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extend the corpus with arXiv papers for a domain playbook or custom query",
    )
    parser.add_argument(
        "--playbook",
        default=None,
        help="Domain playbook id from agentic-playbooks/domain-extension/domains/<id>.yaml",
    )
    parser.add_argument(
        "--list-playbooks",
        action="store_true",
        help="List available domain playbooks and exit",
    )
    parser.add_argument(
        "--query",
        default=None,
        help="Raw arXiv query override (skips playbook query builder)",
    )
    parser.add_argument("--max-results", type=int, default=30, help="Max papers to fetch")
    parser.add_argument(
        "--sort-by",
        default="relevance",
        choices=["relevance", "submittedDate", "lastUpdatedDate"],
        help="arXiv sort field (default: relevance)",
    )
    parser.add_argument("--from-date", default=None, help="Optional local filter YYYYMMDD")
    parser.add_argument("--to-date", default=None, help="Optional local filter YYYYMMDD")
    parser.add_argument("--skip-pdfs", action="store_true", help="Skip PDF download/parse")
    parser.add_argument("--skip-index", action="store_true", help="Skip OpenSearch indexing")
    parser.add_argument(
        "--index-delay",
        type=float,
        default=1.5,
        help="Seconds to sleep between papers during embedding/index (helps avoid Jina 429)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Only list matching papers from arXiv (no DB / PDF / index)",
    )
    parser.add_argument(
        "--show-query",
        action="store_true",
        help="Print the resolved arXiv query and exit",
    )
    parser.add_argument(
        "--domain-tag",
        default=None,
        help="Corpus domain tag to attach on ingest (defaults to --playbook id when set)",
    )
    return parser.parse_args()


def resolve_query(args: argparse.Namespace) -> str:
    if args.query:
        return args.query
    if args.playbook:
        playbook = load_playbook(args.playbook)
        logger.info("Loaded playbook: %s (%s)", playbook.id, playbook.name)
        seed_title = (playbook.seed or {}).get("title")
        if seed_title:
            logger.info("Seed paper: %s", seed_title)
        return playbook.build_arxiv_query()
    raise SystemExit("Provide --playbook <id> or --query '...'. Use --list-playbooks to explore.")


def resolve_domain_tags(args: argparse.Namespace) -> list[str]:
    """Domain tags stored on papers for hybrid-search /ask filtering."""
    if args.domain_tag:
        return normalize_domains([args.domain_tag])
    if args.playbook:
        return normalize_domains([args.playbook])
    return []


async def index_papers_by_arxiv_ids(arxiv_ids: list[str], index_delay: float = 0.0) -> dict:
    """Index specific papers from Postgres into OpenSearch, with optional pacing."""
    if not arxiv_ids:
        return {"papers_processed": 0, "total_chunks_indexed": 0, "total_errors": 0}

    # Ensure domains keyword exists on the live index before writing chunks
    opensearch_client = make_opensearch_client()
    opensearch_client.setup_indices(force=False)

    database = make_database()
    indexing_service = make_hybrid_indexing_service()

    totals = {
        "papers_processed": 0,
        "total_chunks_created": 0,
        "total_chunks_indexed": 0,
        "total_embeddings_generated": 0,
        "total_errors": 0,
    }

    with database.get_session() as session:
        from src.models.paper import Paper

        for idx, arxiv_id in enumerate(arxiv_ids):
            paper = session.query(Paper).filter(Paper.arxiv_id == arxiv_id).first()
            if not paper:
                logger.warning("Paper %s not found in Postgres; skipping index", arxiv_id)
                totals["total_errors"] += 1
                continue

            paper_dict = {
                "id": str(paper.id),
                "arxiv_id": paper.arxiv_id,
                "title": paper.title,
                "authors": paper.authors,
                "abstract": paper.abstract,
                "categories": paper.categories,
                "domains": paper.domains or [],
                "published_date": paper.published_date,
                "raw_text": paper.raw_text,
                "sections": paper.sections,
            }
            logger.info("Indexing paper %s (%s/%s)", arxiv_id, idx + 1, len(arxiv_ids))
            stats = await indexing_service.index_papers_batch(papers=[paper_dict], replace_existing=True)
            for key in totals:
                totals[key] += stats.get(key, 0)

            if index_delay > 0 and idx < len(arxiv_ids) - 1:
                await asyncio.sleep(index_delay)

    return totals


async def run_extend(
    query: str,
    max_results: int,
    sort_by: str,
    from_date: Optional[str],
    to_date: Optional[str],
    skip_pdfs: bool,
    skip_index: bool,
    dry_run: bool,
    index_delay: float,
    domains: Optional[list[str]] = None,
) -> dict:
    arxiv_client = make_arxiv_client()

    if dry_run:
        papers = await arxiv_client.fetch_papers(
            max_results=max_results,
            search_query=query,
            sort_by=sort_by,
            from_date=from_date,
            to_date=to_date,
        )
        logger.info("Dry-run: found %s papers", len(papers))
        for paper in papers:
            cats = ", ".join(paper.categories or [])
            print(f"- {paper.arxiv_id}: {paper.title} [{cats}]")
        return {"papers_fetched": len(papers), "dry_run": True}

    database = make_database()

    pdf_parser = make_pdf_parser_service()
    metadata_fetcher = MetadataFetcher(
        arxiv_client=arxiv_client,
        pdf_parser=pdf_parser,
        pdf_cache_dir=arxiv_client.pdf_cache_dir,
        max_concurrent_downloads=arxiv_client._settings.max_concurrent_downloads,
        max_concurrent_parsing=arxiv_client._settings.max_concurrent_parsing,
    )

    if domains:
        logger.info("Tagging ingested papers with domains=%s", domains)

    with database.get_session() as session:
        results = await metadata_fetcher.fetch_and_process_papers(
            max_results=max_results,
            from_date=from_date,
            to_date=to_date,
            process_pdfs=not skip_pdfs,
            store_to_db=True,
            db_session=session,
            search_query=query,
            sort_by=sort_by,
            domains=domains or None,
        )

    logger.info(
        "Ingest complete: fetched=%s stored=%s pdfs=%s errors=%s",
        results.get("papers_fetched"),
        results.get("papers_stored"),
        results.get("pdfs_downloaded"),
        len(results.get("errors", [])),
    )

    stored_ids = results.get("stored_arxiv_ids") or []
    if not skip_index and stored_ids:
        index_stats = await index_papers_by_arxiv_ids(stored_ids, index_delay=index_delay)
        results["index_stats"] = index_stats
        logger.info("Index complete: %s", index_stats)
    elif skip_index:
        logger.info("Skipping OpenSearch indexing (--skip-index)")

    return results


def main() -> None:
    args = parse_args()

    if args.list_playbooks:
        playbooks = list_playbooks()
        if not playbooks:
            print("No playbooks found in agentic-playbooks/domain-extension/domains/")
            return
        print("Available domain playbooks:")
        for playbook_id in playbooks:
            playbook = load_playbook(playbook_id)
            print(f"- {playbook_id}: {playbook.name}")
        return

    query = resolve_query(args)
    domain_tags = resolve_domain_tags(args)
    logger.info("Using query: %s", query)

    if args.show_query:
        print(query)
        return

    started = time.time()
    results = asyncio.run(
        run_extend(
            query=query,
            max_results=args.max_results,
            sort_by=args.sort_by,
            from_date=args.from_date,
            to_date=args.to_date,
            skip_pdfs=args.skip_pdfs,
            skip_index=args.skip_index,
            dry_run=args.dry_run,
            index_delay=args.index_delay,
            domains=domain_tags,
        )
    )
    results["elapsed_seconds"] = round(time.time() - started, 1)
    if domain_tags:
        results["domains"] = domain_tags
    print(results)


if __name__ == "__main__":
    main()
