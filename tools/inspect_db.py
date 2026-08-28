#!/usr/bin/env python3
"""Inspect Paper Curator Postgres data from the command line.

Examples (host laptop — use localhost):

  POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \\
  uv run python tools/inspect_db.py --summary

  POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \\
  uv run python tools/inspect_db.py --list --limit 20

  POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \\
  uv run python tools/inspect_db.py --search "synthetic population"

Also see docs/domain-extension/guide.md § Postgres CLI for raw `psql` access.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from sqlalchemy import func, or_

from src.db.factory import make_database
from src.models.paper import Paper


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Inspect papers stored in PostgreSQL")
    parser.add_argument("--summary", action="store_true", help="Show counts and PDF-processed stats")
    parser.add_argument("--list", action="store_true", help="List recent papers")
    parser.add_argument("--search", default=None, help="ILIKE search on title/abstract")
    parser.add_argument("--arxiv-id", default=None, help="Show one paper by arXiv id")
    parser.add_argument("--limit", type=int, default=15, help="Max rows for --list/--search")
    return parser.parse_args()


def print_paper(paper: Paper, verbose: bool = False) -> None:
    cats = ", ".join(paper.categories or []) if isinstance(paper.categories, list) else paper.categories
    domains = ", ".join(paper.domains or []) if isinstance(getattr(paper, "domains", None), list) else getattr(paper, "domains", [])
    text_len = len(paper.raw_text or "")
    print(f"- {paper.arxiv_id}: {paper.title}")
    print(f"  categories={cats} | domains={domains} | pdf_processed={paper.pdf_processed} | raw_text_chars={text_len}")
    if verbose:
        print(f"  published={paper.published_date} | created={paper.created_at}")
        abstract = (paper.abstract or "")[:300].replace("\n", " ")
        print(f"  abstract: {abstract}...")


_HOST_HINT = """
Could not reach Postgres. If you are on the host (not inside Docker), override
the Docker hostname from .env, e.g.:

  POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \\
  uv run python tools/inspect_db.py --summary --list

Inside Compose networks, host `postgres` is correct.
See docs/domain-extension/guide.md § inspect_db outputs.
""".strip()


def main() -> None:
    args = parse_args()
    if not any([args.summary, args.list, args.search, args.arxiv_id]):
        args.summary = True
        args.list = True

    try:
        database = make_database()
    except Exception as exc:  # noqa: BLE001 — surface ops hint, then re-raise
        msg = str(exc).lower()
        if "postgres" in msg or "name resolution" in msg or "could not translate" in msg:
            print(_HOST_HINT, file=sys.stderr)
        raise

    with database.get_session() as session:
        if args.summary:
            total = session.query(func.count(Paper.id)).scalar() or 0
            processed = session.query(func.count(Paper.id)).filter(Paper.pdf_processed.is_(True)).scalar() or 0
            with_text = (
                session.query(func.count(Paper.id))
                .filter(Paper.raw_text.isnot(None), Paper.raw_text != "")
                .scalar()
                or 0
            )
            print(f"papers total={total} | pdf_processed={processed} | with raw_text={with_text}")

        if args.arxiv_id:
            paper = session.query(Paper).filter(Paper.arxiv_id == args.arxiv_id).first()
            if not paper:
                # allow id without version suffix
                paper = session.query(Paper).filter(Paper.arxiv_id.like(f"{args.arxiv_id}%")).first()
            if not paper:
                print(f"No paper found for arxiv_id={args.arxiv_id}")
            else:
                print_paper(paper, verbose=True)
            return

        if args.search:
            pattern = f"%{args.search}%"
            papers = (
                session.query(Paper)
                .filter(or_(Paper.title.ilike(pattern), Paper.abstract.ilike(pattern)))
                .order_by(Paper.created_at.desc())
                .limit(args.limit)
                .all()
            )
            print(f"search={args.search!r} matches={len(papers)}")
            for paper in papers:
                print_paper(paper)
            return

        if args.list:
            papers = session.query(Paper).order_by(Paper.created_at.desc()).limit(args.limit).all()
            print(f"latest {len(papers)} papers:")
            for paper in papers:
                print_paper(paper)


if __name__ == "__main__":
    main()
