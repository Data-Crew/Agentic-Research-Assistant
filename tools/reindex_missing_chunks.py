#!/usr/bin/env python3
"""Reindex papers that have text in Postgres but zero chunks in OpenSearch.

INC-001 left ~240 arXiv papers with text in Postgres and no chunks after the
Jina quota ran out mid-backfill. This script rebuilds them from the columns
already stored (raw_text, sections, source, pdf_url, domains, authors,
categories, published_date, title, abstract) — no PDF download, no parsing,
and never ``setup_indices(force=True)``.

Dry-run is the default: it reads Postgres and OpenSearch (chunk ids only, no
embeddings) and prints the plan. It never calls Jina and never writes to
OpenSearch. ``--no-dry-run`` indexes for real and stops on the first paper
that ends failed / failed_no_write / mixed_chunks, printing the run's tokens.

Selector per paper (D-004, D-006):

- no text (empty raw_text and no sections): ``skip_no_text`` — not an error;
- zero chunks in OpenSearch: ``to_index``;
- chunks exist but none has a stable ``{arxiv_id}:{i}`` id: ``skip_has_chunks``
  — already indexed with random ids and valid embeddings; never re-embed;
- some stable id present: rechunk in memory (no Jina) from the stored
  sections — if the ids read are exactly the new set the paper is
  ``already_recovered``; anything else is a mixed-chunk retry and is
  ``to_index``.

``--limit N`` caps how many papers would be indexed, not how many are scanned.

Exit code: 0 only when every paper was classified and every selected paper
ended in ``success``. A paper whose chunk ids could not be read lands in
``error`` and is never selected; the run still indexes the others, but exits
1 (dry-run included) so an unread paper is not mistaken for a finished one.
Re-run once OpenSearch answers to cover it.

Examples:

    uv run python tools/reindex_missing_chunks.py
    uv run python tools/reindex_missing_chunks.py --limit 5 --no-dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path
from typing import Optional

# Allow `python tools/reindex_missing_chunks.py` from the repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.db.factory import make_database
from src.repositories.paper import PaperRepository
from src.services.indexing.factory import make_hybrid_indexing_service
from src.services.indexing.hybrid_indexer import FAILING_STATUSES
from src.services.indexing.text_chunker import TextChunker
from src.services.opensearch.factory import make_opensearch_client_fresh

logger = logging.getLogger("reindex_missing_chunks")

BUCKET_TO_INDEX = "to_index"
BUCKET_SKIP_NO_TEXT = "skip_no_text"
BUCKET_SKIP_HAS_CHUNKS = "skip_has_chunks"
BUCKET_ALREADY_RECOVERED = "already_recovered"
BUCKET_ERROR = "error"

BUCKET_ORDER = (
    BUCKET_TO_INDEX,
    BUCKET_ALREADY_RECOVERED,
    BUCKET_SKIP_HAS_CHUNKS,
    BUCKET_SKIP_NO_TEXT,
    BUCKET_ERROR,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Reindex Postgres papers that have text but zero chunks in OpenSearch.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Max papers to index in --no-dry-run (skips do not count).",
    )
    parser.add_argument(
        "--dry-run",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Print the plan and write nothing (default). Pass --no-dry-run to index.",
    )
    return parser


def snapshot_paper(paper) -> dict:
    """Copy the columns the indexer needs before the session closes."""
    return {
        "id": str(paper.id),
        "arxiv_id": paper.arxiv_id,
        "title": paper.title,
        "authors": list(paper.authors or []),
        "abstract": paper.abstract or "",
        "categories": list(paper.categories or []),
        "domains": list(paper.domains or []),
        "source": paper.source,
        "published_date": paper.published_date,
        "pdf_url": paper.pdf_url,
        "raw_text": paper.raw_text,
        "sections": paper.sections,
    }


def paper_has_text(paper: dict) -> bool:
    """True when Postgres holds raw_text or non-empty sections (D-004)."""
    raw_text = paper.get("raw_text") or ""
    sections = paper.get("sections") or []
    return bool(str(raw_text).strip()) or bool(sections)


def is_stable_chunk_id(arxiv_id: str, doc_id: str) -> bool:
    """True for deterministic ``{arxiv_id}:{chunk_index}`` document ids."""
    prefix = f"{arxiv_id}:"
    return doc_id.startswith(prefix) and doc_id[len(prefix) :].isdigit()


def expected_chunk_ids(arxiv_id: str, chunk_count: int) -> set:
    return {f"{arxiv_id}:{i}" for i in range(chunk_count)}


def rechunk_count(chunker: TextChunker, paper: dict) -> int:
    """Number of chunks the stored columns would produce, without Jina."""
    chunks = chunker.chunk_paper(
        title=paper.get("title") or "",
        abstract=paper.get("abstract") or "",
        full_text=paper.get("raw_text") or "",
        arxiv_id=paper["arxiv_id"],
        paper_id=str(paper.get("id") or ""),
        sections=paper.get("sections"),
    )
    return len(chunks)


def classify_os_state(paper: dict, chunk_ids: Optional[set], chunker: TextChunker) -> tuple[str, str]:
    """Bucket for a paper that has text, from the ids read in OpenSearch."""
    arxiv_id = paper["arxiv_id"]
    if chunk_ids is None:
        return BUCKET_ERROR, "could not read chunk ids"
    if not chunk_ids:
        return BUCKET_TO_INDEX, "0 chunks in OpenSearch"
    if not any(is_stable_chunk_id(arxiv_id, doc_id) for doc_id in chunk_ids):
        return BUCKET_SKIP_HAS_CHUNKS, f"{len(chunk_ids)} chunks with random ids"
    expected = expected_chunk_ids(arxiv_id, rechunk_count(chunker, paper))
    if chunk_ids == expected:
        return BUCKET_ALREADY_RECOVERED, "stable ids already complete"
    return BUCKET_TO_INDEX, f"{len(chunk_ids)} chunks; ids differ from rechunk"


def build_plan(papers: list[dict], get_chunk_ids, chunker: TextChunker) -> list[dict]:
    """Classify every paper. ``get_chunk_ids`` is only called for papers with
    text; it may return None when the OpenSearch read fails."""
    plan = []
    for paper in papers:
        arxiv_id = paper["arxiv_id"]
        if not paper_has_text(paper):
            bucket, detail = BUCKET_SKIP_NO_TEXT, "no text in Postgres"
        else:
            bucket, detail = classify_os_state(paper, get_chunk_ids(arxiv_id), chunker)
        plan.append(
            {
                "arxiv_id": arxiv_id,
                "title": paper.get("title") or "",
                "bucket": bucket,
                "detail": detail,
                "paper": paper,
            }
        )
    return plan


def _make_chunker() -> TextChunker:
    from src.config import get_settings

    settings = get_settings().chunking
    return TextChunker(
        chunk_size=settings.chunk_size,
        overlap_size=settings.overlap_size,
        min_chunk_size=settings.min_chunk_size,
    )


def print_plan(plan: list[dict], selected_ids: set) -> None:
    for row in plan:
        marker = ""
        if row["bucket"] == BUCKET_TO_INDEX:
            marker = "INDEX" if row["arxiv_id"] in selected_ids else "over_limit"
        print(f"{row['bucket']}\t{marker}\t{row['arxiv_id']}\t{row['title'][:70]}\t{row['detail']}")

    counts = {bucket: 0 for bucket in BUCKET_ORDER}
    for row in plan:
        counts[row["bucket"]] = counts.get(row["bucket"], 0) + 1
    summary = " ".join(f"{bucket}={counts.get(bucket, 0)}" for bucket in BUCKET_ORDER)
    print(f"\n{summary} selected={len(selected_ids)}")


async def run(args: argparse.Namespace) -> int:
    database = make_database()
    with database.get_session() as session:
        papers = [snapshot_paper(p) for p in PaperRepository(session).get_all(limit=100_000, offset=0)]

    opensearch_client = make_opensearch_client_fresh()
    chunker = _make_chunker()

    plan = build_plan(papers, opensearch_client.get_chunk_ids, chunker)

    to_index = [row for row in plan if row["bucket"] == BUCKET_TO_INDEX]
    selected = to_index[: args.limit] if args.limit is not None else to_index
    selected_ids = {row["arxiv_id"] for row in selected}

    print_plan(plan, selected_ids)

    unread = [row["arxiv_id"] for row in plan if row["bucket"] == BUCKET_ERROR]
    clean_exit = 1 if unread else 0

    def report_unread() -> None:
        if unread:
            print(
                f"unread: {len(unread)} paper(s) could not be read from OpenSearch and were not "
                f"evaluated ({', '.join(unread[:10])}{', ...' if len(unread) > 10 else ''}); "
                "re-run to cover them. Exiting 1."
            )

    if args.dry_run or not selected:
        report_unread()
        return clean_exit

    indexing = make_hybrid_indexing_service()
    indexing.opensearch_client.setup_indices(force=False)

    processed = 0
    total_tokens = 0
    total_chunks_indexed = 0
    for row in selected:
        arxiv_id = row["arxiv_id"]
        stats = await indexing.index_paper(row["paper"])
        processed += 1
        chunks_indexed = int(stats.get("chunks_indexed", 0) or 0)
        tokens = int(stats.get("total_tokens", 0) or 0)
        total_tokens += tokens
        total_chunks_indexed += chunks_indexed
        per_chunk = tokens / chunks_indexed if chunks_indexed else 0.0
        print(
            f"{arxiv_id}: chunks_indexed={chunks_indexed} "
            f"with_page_start={stats.get('chunks_with_page_start', 0)} "
            f"total_tokens={tokens} tokens_per_chunk={per_chunk:.0f} "
            f"status={stats.get('status')}"
        )
        if stats.get("status") in FAILING_STATUSES:
            avg = total_tokens / total_chunks_indexed if total_chunks_indexed else 0.0
            print(
                f"stopping on {arxiv_id} ({stats.get('status')}): "
                f"papers={processed} total_tokens={total_tokens} "
                f"tokens_per_chunk_avg={avg:.0f}"
            )
            return 1

    avg = total_tokens / total_chunks_indexed if total_chunks_indexed else 0.0
    print(f"done: papers={processed} total_tokens={total_tokens} tokens_per_chunk_avg={avg:.0f}")
    report_unread()
    return clean_exit


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_parser().parse_args()
    raise SystemExit(asyncio.run(run(args)))


if __name__ == "__main__":
    main()
