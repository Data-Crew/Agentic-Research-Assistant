#!/usr/bin/env python3
"""Re-parse arXiv papers so their chunks gain a page citation.

The daily DAG only indexes papers it just stored. Papers indexed before page
provenance existed stay without ``page_start`` until this tool downloads the
PDF again and replaces their chunks.

Local uploads (IRS, FAA, ye-2009-ipu) are listed and skipped. Re-run
``tools/ingest_local.py`` for those. A query never triggers this work.

Dry-run is the default. Nothing is written unless you pass ``--no-dry-run``.

From a laptop shell, ``.env`` points at the Docker hostnames ``postgres`` and
``opensearch``. Override them or the client cannot resolve ``postgres``.
Inside Compose, use the ``ingest`` service instead: it already has those
hostnames. Operator guide: ``docs/hybrid-search/backfill-pages.md``.

Examples:

    export POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db
    export OPENSEARCH__HOST=http://localhost:9200

    uv run python tools/backfill_pages.py --domains synthetic-population

    uv run python tools/backfill_pages.py \\
      --domains synthetic-population --domains knowledge-graphs --domains graph-traversal

    uv run python tools/backfill_pages.py --domains cs-ai --limit 20 --no-dry-run --index-delay 2
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

# Allow `python tools/backfill_pages.py` from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.repositories.paper import PaperRepository
from src.schemas.arxiv.paper import ArxivPaper, PaperCreate
from src.services.arxiv.source import plan_backfill
from src.services.indexing.factory import make_hybrid_indexing_service

logger = logging.getLogger("backfill_pages")

LOCAL_HINT = "re-run ingest_local.py"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Re-parse arXiv papers in selected domains so chunks cite a page.")
    parser.add_argument(
        "--domains",
        action="append",
        required=True,
        help="Corpus tag to include. Repeat for more than one. Example: --domains synthetic-population",
    )
    parser.add_argument("--limit", type=int, default=None, help="Max papers to reparse (skips do not count).")
    parser.add_argument(
        "--dry-run",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Print the plan and write nothing (default). Pass --no-dry-run to download, reparse, and reindex.",
    )
    parser.add_argument(
        "--index-delay",
        type=float,
        default=0.0,
        help="Seconds to wait between papers when writing, to ease embedding rate limits.",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=200,
        help="Page ceiling for this run. The API default (50) skips a long paper instead of citing it.",
    )
    return parser


def _snapshot(paper) -> dict:
    """Copy the columns the backfill needs before the session closes."""
    published = paper.published_date
    return {
        "arxiv_id": paper.arxiv_id,
        "title": paper.title,
        "authors": list(paper.authors or []),
        "abstract": paper.abstract or "",
        "categories": list(paper.categories or []),
        "domains": list(paper.domains or []),
        "published_date": published,
        "pdf_url": paper.pdf_url,
        "source": paper.source,
        "sections": paper.sections,
    }


def count_chunks_with_page(opensearch_client, arxiv_id: str) -> Optional[int]:
    """How many of a paper's chunks carry ``page_start``; None if the read fails."""
    try:
        response = opensearch_client.client.count(
            index=opensearch_client.index_name,
            body={
                "query": {
                    "bool": {
                        "filter": [
                            {"term": {"arxiv_id": arxiv_id}},
                            {"exists": {"field": "page_start"}},
                        ]
                    }
                }
            },
        )
        return int(response["count"])
    except Exception as exc:
        logger.warning("Could not read chunk pages for %s: %s", arxiv_id, exc)
        return None


def select_papers(papers: list, requested_domains: list[str], page_counter=None) -> list[dict]:
    """Plan every stored paper. Domain misses are omitted from the plan.

    :param page_counter: ``arxiv_id -> Optional[int]``, chunks with a page in
        OpenSearch. Called only for papers whose Postgres sections have pages,
        to catch a paper whose index failed after its sections were stored.
        When the read fails the paper keeps ``skip_has_pages`` and is marked
        ``page_check_failed`` so the run can report it.
    """
    planned = []
    for paper in papers:
        row = _snapshot(paper)
        chunks_have_page = None
        row["page_check_failed"] = False
        first = plan_backfill(
            source=row["source"],
            pdf_url=row["pdf_url"],
            domains=row["domains"],
            sections=row["sections"],
            requested_domains=requested_domains,
        )
        if first == "skip_has_pages" and page_counter is not None:
            count = page_counter(row["arxiv_id"])
            if count is None:
                row["page_check_failed"] = True
            else:
                chunks_have_page = count > 0
        action = plan_backfill(
            source=row["source"],
            pdf_url=row["pdf_url"],
            domains=row["domains"],
            sections=row["sections"],
            requested_domains=requested_domains,
            chunks_have_page=chunks_have_page,
        )
        if action == "skip_domain":
            continue
        row["action"] = action
        planned.append(row)
    return planned


def format_plan_line(item: dict) -> str:
    domains = ",".join(item["domains"])
    line = f"{item['action']}\t{item['arxiv_id']}\t{item['title']}\tdomains={domains}"
    if item["action"] == "skip_local":
        line += f"\t{LOCAL_HINT}"
    return line


def _as_arxiv_paper(row: dict) -> ArxivPaper:
    published = row["published_date"]
    if isinstance(published, datetime):
        published = published.date().isoformat()
    return ArxivPaper(
        arxiv_id=row["arxiv_id"],
        title=row["title"],
        authors=list(row["authors"] or []),
        abstract=row["abstract"] or "",
        categories=list(row["categories"] or []),
        published_date=str(published),
        pdf_url=row["pdf_url"],
    )


async def reparse_one(row: dict, parser, arxiv_client) -> dict | None:
    """Download with force, parse, and return fields for the papers row.

    A paper that is too long or fails to parse is skipped. One failure must
    not stop the rest of the domain.
    """
    from src.exceptions import PDFParsingException, PDFValidationError

    arxiv_paper = _as_arxiv_paper(row)
    try:
        pdf_path = await arxiv_client.download_pdf(arxiv_paper, True)
    except Exception as exc:
        logger.warning("Skipping %s: download failed: %s", row["arxiv_id"], exc)
        return None
    if not pdf_path:
        logger.warning("Skipping %s: download failed", row["arxiv_id"])
        return None
    try:
        pdf_content = await parser.parse_pdf(pdf_path)
    except (PDFParsingException, PDFValidationError) as exc:
        logger.warning("Skipping %s: %s", row["arxiv_id"], exc)
        return None
    if not pdf_content:
        logger.warning("Skipping %s: parser returned nothing", row["arxiv_id"])
        return None
    return {
        "raw_text": pdf_content.raw_text,
        "sections": [section.model_dump() for section in pdf_content.sections],
        "references": list(pdf_content.references or []),
        "parser_used": pdf_content.parser_used.value if pdf_content.parser_used else None,
        "parser_metadata": pdf_content.metadata or {},
        "pdf_processed": True,
        "pdf_processing_date": datetime.now(),
    }


async def run(args: argparse.Namespace) -> int:
    from src.db.factory import make_database
    from src.services.arxiv.factory import make_arxiv_client
    from src.services.opensearch.factory import make_opensearch_client_fresh

    opensearch_client = make_opensearch_client_fresh()
    database = make_database()
    with database.get_session() as session:
        papers = PaperRepository(session).get_all(limit=100_000, offset=0)
        plan = select_papers(
            papers,
            args.domains,
            page_counter=lambda arxiv_id: count_chunks_with_page(opensearch_client, arxiv_id),
        )

    local = [item for item in plan if item["action"] == "skip_local"]
    ready = [item for item in plan if item["action"] == "skip_has_pages"]
    todo = [item for item in plan if item["action"] == "reparse"]
    if args.limit is not None:
        todo = todo[: args.limit]

    for item in plan:
        if item["action"] == "reparse" and item not in todo:
            continue
        print(format_plan_line(item))

    unchecked = [item["arxiv_id"] for item in plan if item.get("page_check_failed")]

    print(f"\nreparse={len(todo)} skip_local={len(local)} skip_has_pages={len(ready)} dry_run={args.dry_run}")
    if local:
        print("Local documents to upload again with ingest_local.py:")
        for item in local:
            print(f"  {item['arxiv_id']}")

    def report_unchecked() -> None:
        if unchecked:
            print(
                f"page_check_failed: {len(unchecked)} paper(s) kept as skip_has_pages because OpenSearch "
                f"could not be read ({', '.join(unchecked[:10])}{', ...' if len(unchecked) > 10 else ''}); "
                "re-run to check them. Exiting 1."
            )

    if args.dry_run or not todo:
        report_unchecked()
        return 1 if unchecked else 0

    from src.config import get_settings
    from src.services.pdf_parser.parser import PDFParserService

    settings = get_settings()
    arxiv_client = make_arxiv_client()
    parser = PDFParserService(
        max_pages=args.max_pages,
        max_file_size_mb=settings.pdf_parser.max_file_size_mb,
        do_ocr=settings.pdf_parser.do_ocr,
        do_table_structure=settings.pdf_parser.do_table_structure,
    )
    indexing = make_hybrid_indexing_service()
    indexing.opensearch_client.setup_indices(force=False)

    parsed_ok = 0
    failed: list[str] = []
    skipped = 0
    for index, item in enumerate(todo):
        try:
            parsed = await reparse_one(item, parser, arxiv_client)
        except Exception as exc:
            logger.warning("Skipping %s: %s", item["arxiv_id"], exc)
            parsed = None
        if not parsed:
            skipped += 1
            continue
        parsed_ok += 1
        paper_create = PaperCreate(
            arxiv_id=item["arxiv_id"],
            title=item["title"],
            authors=list(item["authors"] or []),
            abstract=item["abstract"] or "",
            categories=list(item["categories"] or []),
            published_date=item["published_date"],
            pdf_url=item["pdf_url"],
            domains=list(item["domains"] or []),
            source="arxiv",
            **parsed,
        )
        with database.get_session() as session:
            stored = PaperRepository(session).upsert(paper_create)
            payload = {
                "id": str(stored.id),
                "arxiv_id": stored.arxiv_id,
                "title": stored.title,
                "authors": stored.authors,
                "abstract": stored.abstract,
                "categories": stored.categories,
                "domains": stored.domains,
                "source": stored.source,
                "published_date": stored.published_date,
                "pdf_url": stored.pdf_url,
                "raw_text": stored.raw_text,
                "sections": stored.sections,
            }
        # The indexer reports failures in its stats instead of raising
        # (D-003/D-006). Read the state: anything but success is a failure,
        # even though Postgres already holds the parsed sections with pages.
        # The next run's page check in OpenSearch picks the paper up again.
        try:
            stats = await indexing.index_papers_batch(papers=[payload], replace_existing=True)
            statuses = stats.get("statuses") or ["failed"]
            status = statuses[0]
        except Exception as exc:
            logger.warning("Index raised for %s: %s", item["arxiv_id"], exc)
            status = "failed"
        if status != "success":
            logger.warning("Index for %s ended %s; it will be retried on the next run", item["arxiv_id"], status)
            failed.append(f"{item['arxiv_id']} ({status})")
            parsed_ok -= 1
            continue
        if args.index_delay > 0 and index < len(todo) - 1:
            await asyncio.sleep(args.index_delay)

    print(f"indexed={parsed_ok} skipped={skipped} failed={len(failed)}")
    if failed:
        print(f"index_failed: {', '.join(failed)}")
    report_unchecked()
    return 1 if failed or unchecked else 0


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_parser().parse_args()
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
