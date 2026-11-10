#!/usr/bin/env python3
"""Ingest local documents (PDF, Markdown, YAML) into a profile family (scientific or operational).

This is a source, not a feature by itself. Each PDF is tagged with the corpus
domain and a unique doc id, then stored in Postgres and indexed into the shared
OpenSearch index.

Examples:

  # Scientific family (Ye 2009 IPU)
  uv run python tools/ingest_local.py \
    --profile scientific \
    --pdf data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf \
    --domains synthetic-population \
    --doc-id ye-2009-ipu \
    --dry-run

  # Operational family (IRS Pub 596)
  uv run python tools/ingest_local.py \
    --profile operational \
    --pdf data/ingest_pdfs/operational/p596.pdf \
    --domains irs-2025 \
    --doc-id irs:p596-2025 \
    --dry-run

  # Ingest (host DB/OpenSearch)
  POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
  OPENSEARCH__HOST=http://localhost:9200 \
  uv run python tools/ingest_local.py \
    --profile operational \
    --pdf data/ingest_pdfs/operational/p596.pdf \
    --domains irs-2025 \
    --doc-id irs:p596-2025
"""

from __future__ import annotations

import argparse
import asyncio
import fnmatch
import logging
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import get_settings
from src.db.factory import make_database
from src.repositories.paper import PaperRepository
from src.schemas.arxiv.paper import PaperCreate
from src.services.indexing.factory import make_hybrid_indexing_service
from src.services.opensearch.factory import make_opensearch_client
from src.services.pdf_parser.parser import PDFParserService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("ingest_local")

VALID_PROFILES = {"scientific", "operational"}
OPERATIONAL_DOMAIN_PREFIXES = {"irs", "faa"}
SUPPORTED_EXTENSIONS = {".pdf", ".md", ".yaml", ".yml"}

# Indexer read-back states (D-006) that count as a successful ingest.
INDEX_STATE_TO_STATUS = {
    "success": "indexed",
    "mixed_chunks": "chunks_mixtos",
}
FAILING_RESULT_STATUSES = {"chunks_mixtos", "index_failed"}


def index_result_status(state) -> str:
    """Map the indexer's read-back state to this tool's result status.

    Only ``success`` (the ids read back are exactly the new set) is "indexed";
    anything else — including empty, failed and failed_no_write — is
    "index_failed", and mixed chunks get their own status (D-003).
    """
    return INDEX_STATE_TO_STATUS.get(state, "index_failed")


def failing_results(results: list) -> list:
    """Results whose status means the ingest did not fully succeed."""
    return [r for r in results if r.get("status") in FAILING_RESULT_STATUSES]


def slugify(value: str) -> str:
    """Turn a filename/title into a compact id slug."""
    value = value.lower()
    value = re.sub(r"[^\w\s-]", "", value)
    # Treat underscores, spaces, and dashes as separators
    value = re.sub(r"[-_\s]+", "-", value).strip("-")
    return value or "untitled"


def derive_doc_id(pdf_path: Path, profile: str, domains: list[str]) -> str:
    """Derive a stable doc id from the filename and profile."""
    stem = slugify(pdf_path.stem)
    if profile == "operational" and domains:
        prefix = domains[0].split("-")[0]
        if prefix in OPERATIONAL_DOMAIN_PREFIXES:
            return f"{prefix}:{stem}"
    return stem


def derive_authors(profile: str, domains: list[str]) -> list[str]:
    if profile == "operational" and domains:
        prefix = domains[0].split("-")[0]
        if prefix == "irs":
            return ["IRS"]
    return ["unknown"]


def resolve_max_pages(profile: str, cli_override: Optional[int]) -> int:
    """Operational defaults to at least 50 pages unless overridden."""
    if cli_override:
        return cli_override
    settings = get_settings()
    if profile == "operational":
        return max(50, settings.pdf_parser.max_pages)
    return settings.pdf_parser.max_pages


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Ingest local documents (.pdf, .md, .yaml, .yml) into a profile family.",
    )
    parser.add_argument(
        "--profile",
        choices=sorted(VALID_PROFILES),
        default=None,
        help="Profile family (required unless set in --manifest).",
    )
    parser.add_argument("--dir", action="append", default=[], help="Directory to scan for ingestable files (repeatable)")
    parser.add_argument("--pdf", action="append", default=[], help="Single file to ingest (.pdf, .md, .yaml, .yml; repeatable)")
    parser.add_argument(
        "--domains",
        action="extend",
        nargs="+",
        default=None,
        help="Corpus domain tags inside the family; at least one required unless set in --manifest.",
    )
    parser.add_argument("--doc-id", default=None, help="Unique doc id for a single-file ingest")
    parser.add_argument("--include", action="append", default=[], help="Include glob/name (repeatable)")
    parser.add_argument("--exclude", action="append", default=[], help="Exclude glob/name (repeatable)")
    parser.add_argument("--recursive", action="store_true", help="Scan directories recursively")
    parser.add_argument("--manifest", default=None, help="Optional YAML manifest (CLI overrides on conflict)")
    parser.add_argument("--dry-run", action="store_true", help="List files, ids, tags; no DB/OpenSearch writes")
    parser.add_argument("--skip-index", action="store_true", help="Store in Postgres but do not index")
    parser.add_argument("--title", default=None, help="Override title")
    parser.add_argument(
        "--authors",
        default=None,
        help="Override authors as comma-separated list",
    )
    parser.add_argument("--abstract", default=None, help="Override abstract")
    parser.add_argument(
        "--published-date",
        default=None,
        help="Override published date (ISO-8601; default is file mtime)",
    )
    parser.add_argument(
        "--max-pages",
        type=int,
        default=None,
        help="Max PDF pages to parse (default: 30 scientific, 50 operational)",
    )
    return parser.parse_args()


def load_manifest(manifest_path: Path) -> dict:
    with manifest_path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def merge_manifest(args: argparse.Namespace) -> None:
    if not args.manifest:
        return
    manifest = load_manifest(Path(args.manifest))
    if not args.profile and manifest.get("profile"):
        args.profile = manifest["profile"]
    if not args.domains and manifest.get("domains"):
        args.domains = manifest["domains"]
    if not args.include and manifest.get("include"):
        args.include = manifest["include"]
    if not args.exclude and manifest.get("exclude"):
        args.exclude = manifest["exclude"]


def validate_args(args: argparse.Namespace) -> None:
    if not args.profile:
        raise SystemExit("--profile (scientific|operational) is required (or set in --manifest).")
    if not args.domains:
        raise SystemExit("--domains is required (or set in --manifest).")
    if args.doc_id and (len(args.pdf) != 1 or len(args.dir) > 0):
        raise SystemExit("--doc-id is only valid for a single --pdf ingest.")

    # Refuse obvious family/domain mismatches (e.g., tax domain under scientific)
    if args.profile == "scientific" and any(
        any(d.startswith(p) or d == p for p in OPERATIONAL_DOMAIN_PREFIXES) for d in args.domains
    ):
        raise SystemExit(
            "Refusing scientific profile with operational-looking domains. "
            "Use --profile operational for tax / FAA / operational docs."
        )
    if args.profile == "operational" and not any(
        any(d.startswith(p) or d == p for p in OPERATIONAL_DOMAIN_PREFIXES) for d in args.domains
    ):
        raise SystemExit(
            "Refusing operational profile without a known operational domain "
            "(e.g. irs-2025, faa-...). Use --profile scientific for research papers."
        )


def matches_pattern(name: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        if fnmatch.fnmatch(name, pattern) or fnmatch.fnmatch(name, f"*{pattern}*"):
            return True
    return False


def has_supported_extension(p: Path) -> bool:
    return p.suffix.lower() in SUPPORTED_EXTENSIONS


def collect_files(args: argparse.Namespace) -> list[tuple[Path, str]]:
    """Return (path, reason) pairs. reason is empty if selected, otherwise skip note."""
    candidates: list[Path] = []
    for pdf_arg in args.pdf:
        p = Path(pdf_arg)
        if not p.exists():
            logger.warning("File not found: %s", p)
            continue
        if not has_supported_extension(p):
            logger.warning("Unsupported file type: %s", p)
            continue
        candidates.append(p)

    for dir_arg in args.dir:
        d = Path(dir_arg)
        if not d.is_dir():
            logger.warning("Not a directory: %s", d)
            continue
        for ext in SUPPORTED_EXTENSIONS:
            if args.recursive:
                candidates.extend(d.rglob(f"*{ext}"))
            else:
                candidates.extend(d.glob(f"*{ext}"))

    # Deduplicate while preserving order
    seen: set[Path] = set()
    unique: list[Path] = []
    for p in candidates:
        rp = p.resolve()
        if rp in seen:
            continue
        seen.add(rp)
        unique.append(rp)

    results: list[tuple[Path, str]] = []
    for p in unique:
        name = p.name

        if args.include and not matches_pattern(name, args.include):
            results.append((p, f"skip (not in --include)"))
            continue
        if matches_pattern(name, args.exclude):
            results.append((p, "skip (excluded)"))
            continue
        results.append((p, ""))

    return results


def first_substantial_paragraph(sections: list[dict]) -> str:
    if not sections:
        return ""
    for section in sections:
        text = section.get("content", "") if isinstance(section, dict) else str(section)
        text = text.strip()
        if len(text) > 120:
            return text
    # fall back to first non-empty text
    for section in sections:
        text = section.get("content", "") if isinstance(section, dict) else str(section)
        text = text.strip()
        if text:
            return text
    return ""


def parse_markdown(file_path: Path) -> dict:
    """Parse a Markdown file into sections and raw text."""
    text = file_path.read_text(encoding="utf-8")
    # Split on headings (#, ##, ###) while keeping the heading line
    pattern = re.compile(r"^(#{1,3}\s+.*)$", re.MULTILINE)
    parts = pattern.split(text)

    sections: list[dict] = []
    if len(parts) == 1:
        # No headings; whole file is one section
        sections.append({"title": file_path.stem, "content": text.strip()})
    else:
        # parts[0] is front matter before first heading (may be empty)
        if parts[0].strip():
            sections.append({"title": "front matter", "content": parts[0].strip()})
        for i in range(1, len(parts), 2):
            heading = parts[i].strip()
            content = parts[i + 1].strip() if i + 1 < len(parts) else ""
            sections.append({"title": heading.lstrip("#").strip(), "content": content})

    return {
        "title": file_path.stem,
        "authors": None,
        "abstract": None,
        "raw_text": text,
        "sections": sections,
        "references": [],
        "parser_used": "markdown",
        "parser_metadata": {},
        "pdf_processed": True,
        "pdf_processing_date": datetime.now(),
    }


def parse_yaml_file(file_path: Path) -> dict:
    """Parse a YAML file as a single text block with optional front comments."""
    text = file_path.read_text(encoding="utf-8")
    sections = [{"title": file_path.stem, "content": text.strip()}]
    return {
        "title": file_path.stem,
        "authors": None,
        "abstract": None,
        "raw_text": text,
        "sections": sections,
        "references": [],
        "parser_used": "yaml",
        "parser_metadata": {},
        "pdf_processed": True,
        "pdf_processing_date": datetime.now(),
    }


def parse_text_file(file_path: Path) -> dict:
    """Dispatch to the right parser for .md / .yaml / .yml files."""
    ext = file_path.suffix.lower()
    if ext == ".md":
        return parse_markdown(file_path)
    if ext in {".yaml", ".yml"}:
        return parse_yaml_file(file_path)
    raise ValueError(f"Unsupported text file type: {ext}")


def build_paper_dict(
    pdf_path: Path,
    doc_id: str,
    profile: str,
    domains: list[str],
    parsed: dict,
    args: argparse.Namespace,
) -> dict:
    title = args.title or parsed.get("title") or pdf_path.stem
    authors = args.authors.split(",") if args.authors else parsed.get("authors") or derive_authors(profile, domains)
    authors = [a.strip() for a in authors if a.strip()]

    if args.abstract:
        abstract = args.abstract
    elif parsed.get("abstract"):
        abstract = parsed["abstract"]
    else:
        abstract = first_substantial_paragraph(parsed.get("sections", [])) or title

    if args.published_date:
        published_date = datetime.fromisoformat(args.published_date)
    else:
        mtime = pdf_path.stat().st_mtime
        published_date = datetime.fromtimestamp(mtime, tz=timezone.utc)

    all_domains = list(dict.fromkeys(domains + [doc_id]))  # preserve order, dedupe

    return {
        "arxiv_id": doc_id,
        "title": title,
        "authors": authors,
        "abstract": abstract,
        "categories": [],
        "domains": all_domains,
        "published_date": published_date,
        "pdf_url": pdf_path.resolve().as_uri(),
        "source": "local",
        "raw_text": parsed.get("raw_text", ""),
        "sections": parsed.get("sections", []),
        "references": [],
        "parser_used": parsed.get("parser_used"),
        "parser_metadata": parsed.get("parser_metadata") or {},
        "pdf_processed": parsed.get("pdf_processed", False),
        "pdf_processing_date": parsed.get("pdf_processing_date"),
    }


async def parse_and_index(
    doc_path: Path,
    doc_id: str,
    profile: str,
    domains: list[str],
    args: argparse.Namespace,
) -> dict:
    """Parse a document (PDF, Markdown, YAML), store to Postgres, and index to OpenSearch."""
    ext = doc_path.suffix.lower()

    if ext == ".pdf":
        settings = get_settings()
        max_pages = resolve_max_pages(profile, args.max_pages)
        parser = PDFParserService(
            max_pages=max_pages,
            max_file_size_mb=settings.pdf_parser.max_file_size_mb,
            do_ocr=settings.pdf_parser.do_ocr,
            do_table_structure=settings.pdf_parser.do_table_structure,
        )

        try:
            pdf_content = await parser.parse_pdf(doc_path)
        except Exception as exc:
            logger.error("Parse error for %s: %s", doc_path, exc)
            return {
                "doc_id": doc_id,
                "path": str(doc_path),
                "status": "parse_error",
                "chunks_indexed": 0,
            }
        if not pdf_content:
            return {
                "doc_id": doc_id,
                "path": str(doc_path),
                "status": "parse_failed_or_skipped",
                "chunks_indexed": 0,
            }

        parsed = {
            "title": None,
            "authors": None,
            "abstract": None,
            "raw_text": pdf_content.raw_text,
            # model_dump() keeps page_start / page_end / blocks: hand-picking
            # fields here silently dropped the page provenance before.
            "sections": [s.model_dump() for s in pdf_content.sections],
            "references": pdf_content.references or [],
            "parser_used": pdf_content.parser_used.value if pdf_content.parser_used else None,
            "parser_metadata": pdf_content.metadata or {},
            "pdf_processed": True,
            "pdf_processing_date": datetime.now(),
        }
    elif ext in {".md", ".yaml", ".yml"}:
        try:
            parsed = parse_text_file(doc_path)
        except Exception as exc:
            logger.error("Parse error for %s: %s", doc_path, exc)
            return {
                "doc_id": doc_id,
                "path": str(doc_path),
                "status": "parse_error",
                "chunks_indexed": 0,
            }
    else:
        return {
            "doc_id": doc_id,
            "path": str(doc_path),
            "status": "unsupported_file_type",
            "chunks_indexed": 0,
        }

    paper_data = build_paper_dict(doc_path, doc_id, profile, domains, parsed, args)
    paper_create = PaperCreate(**paper_data)

    database = make_database()
    with database.get_session() as session:
        repo = PaperRepository(session)
        stored = repo.upsert(paper_create)
        paper_data["id"] = str(stored.id)
        # Postgres merges domains on re-ingest; OpenSearch must see the union.
        paper_data["domains"] = stored.domains

    if args.skip_index:
        return {
            "doc_id": doc_id,
            "path": str(doc_path),
            "status": "stored_only",
            "chunks_indexed": 0,
        }

    opensearch_client = make_opensearch_client()
    opensearch_client.setup_indices(force=False)

    indexing_service = make_hybrid_indexing_service()
    stats = await indexing_service.index_papers_batch(papers=[paper_data], replace_existing=True)

    # Single-paper batch: the last (only) read-back state decides the status.
    state = (stats.get("statuses") or [None])[-1]
    return {
        "doc_id": doc_id,
        "path": str(doc_path),
        "status": index_result_status(state),
        "index_state": state,
        "chunks_indexed": stats.get("total_chunks_indexed", 0),
    }


async def main() -> None:
    args = parse_args()
    merge_manifest(args)
    validate_args(args)

    file_rows = collect_files(args)
    if not file_rows:
        print("No supported files selected.")
        return

    selected = [p for p, reason in file_rows if not reason]

    if args.dry_run:
        print(f"Dry-run for --profile {args.profile}")
        for p, reason in file_rows:
            if reason:
                print(f"- {p}: {reason}")
            else:
                doc_id = args.doc_id if (args.doc_id and len(selected) == 1) else derive_doc_id(p, args.profile, args.domains)
                all_domains = list(dict.fromkeys(args.domains + [doc_id]))
                print(f"- {p}: doc_id={doc_id} domains={all_domains}")
        return

    if len(selected) > 1 and args.doc_id:
        raise SystemExit("--doc-id is only valid when ingesting a single file.")

    results = []
    for p, reason in file_rows:
        if reason:
            continue
        doc_id = args.doc_id if (args.doc_id and len(selected) == 1) else derive_doc_id(p, args.profile, args.domains)
        result = await parse_and_index(p, doc_id, args.profile, args.domains, args)
        results.append(result)
        logger.info("Ingested %s: %s", doc_id, result)

    indexed = [r for r in results if r["status"] == "indexed"]
    parse_skips = [r for r in results if r["status"] == "parse_failed_or_skipped"]
    print({
        "profile": args.profile,
        "files": len(selected),
        "indexed": len(indexed),
        "parse_skips": len(parse_skips),
        "results": results,
    })

    if failing_results(results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
