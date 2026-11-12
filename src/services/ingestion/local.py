"""Local-document ingestion shared by ``tools/ingest_local.py`` and the
``family_directory_ingestion`` Airflow DAG.

Two callers use this module:

- ``tools/ingest_local.py`` ingests one-off files on the host.
- The ``family_directory_ingestion`` DAG walks family directories twice a
  week: ``<ingest_root>/<profile>/<domain>/<file>`` where ``profile`` is the
  family (``scientific``, ``operational``) and ``domain`` is the immediate
  subdirectory tag (``irs-2025``, ``synthetic-population``, ...).

A document's change signal is the sha256 of its content plus its path
relative to the ingest root, both stored on the ``papers`` row
(``content_hash`` / ``source_path``). Postgres is the state of record;
OpenSearch only receives chunks after the indexer's read-back says
``success``.
"""

from __future__ import annotations

import hashlib
import logging
import re
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterator, Optional, Sequence
from urllib.parse import unquote, urlparse

import yaml
from src.config import get_settings
from src.db.factory import make_database
from src.repositories.paper import PaperRepository
from src.schemas.arxiv.paper import PaperCreate
from src.services.indexing.factory import make_hybrid_indexing_service
from src.services.opensearch.factory import make_opensearch_client
from src.services.pdf_parser.parser import PDFParserService

logger = logging.getLogger(__name__)

OPERATIONAL_DOMAIN_PREFIXES = {"irs", "faa"}
SUPPORTED_EXTENSIONS = {".pdf", ".md", ".yaml", ".yml"}

# Indexer read-back states (D-006) that count as a successful ingest.
INDEX_STATE_TO_STATUS = {
    "success": "indexed",
    "mixed_chunks": "chunks_mixtos",
}
FAILING_RESULT_STATUSES = {"chunks_mixtos", "index_failed"}

#: Families the directory DAG walks, in report order. Adding a family means
#: creating ``<ingest_root>/<profile>/`` and listing it here — no new pipeline.
FAMILY_DIRECTORY_PROFILES: tuple[str, ...] = ("scientific", "operational")

#: Sentinel stored in ``papers.content_hash`` when a brand-new file's index
#: write did not fully succeed. It can never equal a sha256, so the seed and
#: adoption (which only touch an empty hash) leave the row alone, while the
#: directory walk sees it differs from the file's hash and re-ingests it —
#: reported as a retry, not a revision. Without it, a partial index (e.g.
#: ``mixed_chunks``) would leave an empty hash that the next run could adopt
#: or seed as if the document were complete.
CONTENT_HASH_RETRY = "retry"

#: ``file://`` pdf_urls and filesystem paths that contain this tramo are
#: resolved under the mounted ingest root: host paths and the container mount
#: share it. The leading slash keeps "…/metadata/ingest_pdfs/…" from matching.
FILE_URL_INGEST_MARKER = "/data/ingest_pdfs/"

#: Versioned doc-id overrides, resolved relative to the repo (or Airflow home
#: in the container, which mounts ./config at /opt/airflow/config).
INGEST_IDS_RELPATH = Path("config") / "ingest_ids.yaml"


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


def has_supported_extension(p: Path) -> bool:
    return p.suffix.lower() in SUPPORTED_EXTENSIONS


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
    doc_path: Path,
    doc_id: str,
    profile: str,
    domains: list[str],
    parsed: dict,
    *,
    title: Optional[str] = None,
    authors: Optional[str] = None,
    abstract: Optional[str] = None,
    published_date: Optional[str] = None,
) -> dict:
    resolved_title = title or parsed.get("title") or doc_path.stem
    author_list = authors.split(",") if authors else parsed.get("authors") or derive_authors(profile, domains)
    author_list = [a.strip() for a in author_list if a.strip()]

    if abstract:
        resolved_abstract = abstract
    elif parsed.get("abstract"):
        resolved_abstract = parsed["abstract"]
    else:
        resolved_abstract = first_substantial_paragraph(parsed.get("sections", [])) or resolved_title

    if published_date:
        resolved_published = datetime.fromisoformat(published_date)
    else:
        mtime = doc_path.stat().st_mtime
        resolved_published = datetime.fromtimestamp(mtime, tz=timezone.utc)

    all_domains = list(dict.fromkeys(list(domains) + [doc_id]))  # preserve order, dedupe

    return {
        "arxiv_id": doc_id,
        "title": resolved_title,
        "authors": author_list,
        "abstract": resolved_abstract,
        "categories": [],
        "domains": all_domains,
        "published_date": resolved_published,
        "pdf_url": doc_path.resolve().as_uri(),
        "source": "local",
        "raw_text": parsed.get("raw_text", ""),
        "sections": parsed.get("sections", []),
        "references": [],
        "parser_used": parsed.get("parser_used"),
        "parser_metadata": parsed.get("parser_metadata") or {},
        "pdf_processed": parsed.get("pdf_processed", False),
        "pdf_processing_date": parsed.get("pdf_processing_date"),
    }


@dataclass(frozen=True)
class IngestDeps:
    """Injectable collaborators for ``ingest_document`` (tests swap them)."""

    make_database: Callable = make_database
    paper_repository: Callable = PaperRepository
    make_opensearch_client: Callable = make_opensearch_client
    make_indexing_service: Callable = make_hybrid_indexing_service
    get_settings: Callable = get_settings
    pdf_parser_service: Callable = PDFParserService


DEFAULT_DEPS = IngestDeps()


async def ingest_document(
    doc_path: Path,
    doc_id: str,
    profile: str,
    domains: list[str],
    *,
    title: Optional[str] = None,
    authors: Optional[str] = None,
    abstract: Optional[str] = None,
    published_date: Optional[str] = None,
    max_pages: Optional[int] = None,
    skip_index: bool = False,
    session: Optional[Any] = None,
    deps: Optional[IngestDeps] = None,
) -> dict:
    """Parse one local document, upsert it to Postgres and index it.

    Returns the result dict ``tools/ingest_local.py`` has always produced:
    ``doc_id``, ``path``, ``status`` and, when indexing ran, ``index_state``
    and ``chunks_indexed``. ``session`` lets the family run share one DB
    session across files; ``deps`` injects the service factories.
    """
    deps = deps or DEFAULT_DEPS
    ext = doc_path.suffix.lower()

    if ext == ".pdf":
        settings = deps.get_settings()
        # Size gate before the parser: docling returns None for an oversized
        # PDF exactly like a failed parse, so the comparison happens here and
        # both callers (CLI and DAG) share the same criterion.
        if exceeds_max_file_size(doc_path, settings.pdf_parser.max_file_size_mb):
            return {
                "doc_id": doc_id,
                "path": str(doc_path),
                "status": "skipped_size",
                "chunks_indexed": 0,
            }
        parser = deps.pdf_parser_service(
            max_pages=resolve_max_pages(profile, max_pages),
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

    paper_data = build_paper_dict(
        doc_path,
        doc_id,
        profile,
        domains,
        parsed,
        title=title,
        authors=authors,
        abstract=abstract,
        published_date=published_date,
    )
    paper_create = PaperCreate(**paper_data)

    if session is None:
        database = deps.make_database()
        session_context = database.get_session()
    else:
        session_context = nullcontext(session)

    with session_context as db_session:
        repo = deps.paper_repository(db_session)
        stored = repo.upsert(paper_create)
        paper_data["id"] = str(stored.id)
        # Postgres merges domains on re-ingest; OpenSearch must see the union.
        paper_data["domains"] = stored.domains

    if skip_index:
        return {
            "doc_id": doc_id,
            "path": str(doc_path),
            "status": "stored_only",
            "chunks_indexed": 0,
        }

    opensearch_client = deps.make_opensearch_client()
    opensearch_client.setup_indices(force=False)

    indexing_service = deps.make_indexing_service()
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


# --- File state: sha256, relative path, doc-id overrides --------------------


def file_sha256(path: Path) -> str:
    """sha256 of the file content, read in chunks."""
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def exceeds_max_file_size(path: Path, max_file_size_mb: int) -> bool:
    """True when the file is larger than the PDF parser limit."""
    return path.stat().st_size > max_file_size_mb * 1024 * 1024


def default_ingest_ids_path() -> Path:
    """``config/ingest_ids.yaml`` next to the repo root (Airflow home in-container)."""
    return Path(__file__).resolve().parents[3] / INGEST_IDS_RELPATH


def load_doc_id_overrides(ids_file: Optional[Path] = None) -> dict[str, str]:
    """Load ``<profile>/<domain>/<file>`` -> doc id overrides.

    A missing file means derived ids only (with a warning), so a forgotten
    mount degrades instead of crashing the run.
    """
    path = Path(ids_file) if ids_file else default_ingest_ids_path()
    if not path.exists():
        logger.warning("Doc id overrides file not found: %s (derived ids only)", path)
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {str(key): str(value) for key, value in data.items()}


def resolve_doc_id(path: Path, profile: str, domain: str, overrides: dict[str, str]) -> str:
    """Doc id for a family file: ``config/ingest_ids.yaml`` wins, else derived."""
    key = f"{profile}/{domain}/{path.name}"
    return overrides.get(key) or derive_doc_id(path, profile, [domain])


@dataclass(frozen=True)
class FamilyFile:
    """One ingestable file inside ``<ingest_root>/<profile>/<domain>/``."""

    path: Path
    profile: str
    domain: str

    @property
    def rel_path(self) -> str:
        """Path relative to the ingest root, posix style."""
        return f"{self.profile}/{self.domain}/{self.path.name}"


def iter_family_files(ingest_root: Path, profiles: Sequence[str] = FAMILY_DIRECTORY_PROFILES) -> Iterator[FamilyFile]:
    """Yield supported files directly inside ``<root>/<profile>/<domain>/``.

    Only the new two-level layout is read: files sitting directly under a
    profile directory (the old flat layout) are ignored on purpose.
    """
    root = Path(ingest_root)
    for profile in profiles:
        profile_dir = root / profile
        if not profile_dir.is_dir():
            continue
        for domain_dir in sorted(profile_dir.iterdir(), key=lambda p: p.name):
            if domain_dir.name.startswith(".") or not domain_dir.is_dir():
                continue
            for f in sorted(domain_dir.iterdir(), key=lambda p: p.name):
                if f.name.startswith(".") or not f.is_file() or not has_supported_extension(f):
                    continue
                yield FamilyFile(path=f, profile=profile, domain=domain_dir.name)


def translate_file_url(pdf_url: Optional[str], ingest_root: Path) -> Optional[tuple[Path, str]]:
    """Map a stored ``file://`` pdf_url onto the mounted ingest root.

    Local rows keep host paths such as
    ``file:///home/.../data/ingest_pdfs/operational/p596.pdf``; inside the
    Airflow container the same tree is mounted at ``ingest_root``. Only the
    tramo after ``data/ingest_pdfs/`` is reused, so the same translation works
    for host and container paths.

    Returns ``(candidate_path, rel_path)`` or None. None means "not ours":
    non-``file://`` URLs and ``file://`` URLs without the marker are ignored,
    never reported as missing files.
    """
    if not pdf_url or not pdf_url.startswith("file://"):
        return None
    url_path = unquote(urlparse(pdf_url).path)
    marker_at = url_path.find(FILE_URL_INGEST_MARKER)
    if marker_at == -1:
        return None
    rel = url_path[marker_at + len(FILE_URL_INGEST_MARKER) :]
    if not rel:
        return None
    rel_path = PurePosixPath(rel)
    if ".." in rel_path.parts:
        return None
    candidate = Path(ingest_root).joinpath(*rel_path.parts)
    return candidate, rel_path.as_posix()


def source_path_under_ingest_root(path: Path) -> Optional[str]:
    """``<profile>/<domain>/<file>`` when ``path`` sits under a ``data/ingest_pdfs`` tree.

    Works for host paths (``…/data/ingest_pdfs/operational/p596.pdf``) and for
    the container mount (``/opt/airflow/data/ingest_pdfs/…``): only the tramo
    after the marker is kept. Returns None for files outside that tree.
    """
    posix = Path(path).resolve().as_posix()
    marker_at = posix.find(FILE_URL_INGEST_MARKER)
    if marker_at == -1:
        return None
    rel = posix[marker_at + len(FILE_URL_INGEST_MARKER) :]
    if not rel or ".." in rel.split("/"):
        return None
    return rel


def record_ingested_file_state(
    doc_path: Path,
    doc_id: str,
    deps: Optional[IngestDeps] = None,
    *,
    index_failed: bool = False,
) -> Optional[str]:
    """Save ``content_hash``/``source_path`` for a file inside ``data/ingest_pdfs``.

    Called by the CLI after a successful index so a hand-ingested file that
    lives in the family tree is not re-embedded by the directory DAG.
    ``index_failed=True`` stores :data:`CONTENT_HASH_RETRY` instead, but only
    when the row has no hash yet — a failed re-ingest of an already-hashed
    document keeps its real hash, which already forces a revision retry.
    Returns the relative path stored, or None when the file is outside that
    tree (a one-off ingest elsewhere keeps no file state).
    """
    rel = source_path_under_ingest_root(doc_path)
    if rel is None:
        return None
    deps = deps or DEFAULT_DEPS
    database = deps.make_database()
    with database.get_session() as session:
        repo = deps.paper_repository(session)
        paper = repo.get_by_arxiv_id(doc_id)
        if paper is None:
            return None
        if index_failed:
            if getattr(paper, "content_hash", None):
                return None
            paper.content_hash = CONTENT_HASH_RETRY
        else:
            paper.content_hash = file_sha256(doc_path)
        paper.source_path = rel
        repo.update(paper)
    return rel


# --- The run -----------------------------------------------------------------


def _empty_report(ingest_root: Path, profiles: Sequence[str]) -> dict:
    return {
        "ingest_root": str(ingest_root),
        "profiles": list(profiles),
        "files_seen": 0,
        "seeded": 0,
        "seed_missing": [],
        "ingested": [],
        "revised": [],
        "moved": [],
        "skipped": [],
        "duplicates": [],
        "adopted": [],
        "retried": [],
        "skipped_size": [],
        "failed": [],
        "noop": True,
    }


def _seed_local_file_hashes(repo: PaperRepository, ingest_root: Path, report: dict, os_client: Any) -> None:
    """Fill ``content_hash``/``source_path`` for legacy local rows.

    Runs before the directory walk, without Jina and without reindexing. Only
    rows with an empty hash are touched, and only when the file named by their
    ``file://`` pdf_url exists under the ingest root AND the index already
    holds chunks for that ``arxiv_id`` — a row with zero chunks was never
    successfully indexed, so its hash stays empty and the walk re-ingests it.
    A stored hash is never overwritten or emptied: ``pdf_url`` is not updated
    when a file moves, so a seed that cannot find the old path must leave the
    hash alone.
    """
    for paper in repo.get_local_papers_missing_content_hash():
        try:
            if paper.content_hash:
                continue  # never overwrite an existing hash
            translated = translate_file_url(getattr(paper, "pdf_url", None), ingest_root)
            if translated is None:
                continue  # not a file:// under data/ingest_pdfs: ignore
            candidate, rel = translated
            if not candidate.is_file():
                report["seed_missing"].append({"arxiv_id": paper.arxiv_id, "path": rel})
                continue
            chunks = os_client.count_chunks_by_arxiv_id(paper.arxiv_id)
            if chunks is None:
                report["failed"].append(
                    {
                        "arxiv_id": paper.arxiv_id,
                        "stage": "seed_index_check",
                        "error": "chunk count query failed; hash not seeded",
                    }
                )
                continue
            if chunks == 0:
                continue  # never indexed: leave the hash empty for the walk to re-ingest
            paper.content_hash = file_sha256(candidate)
            paper.source_path = rel
            repo.update(paper)
            report["seeded"] += 1
        except Exception as exc:
            logger.error("Seed failed for %s: %s", getattr(paper, "arxiv_id", "?"), exc)
            report["failed"].append({"arxiv_id": getattr(paper, "arxiv_id", None), "stage": "seed", "error": str(exc)})


async def _ingest_family_file(
    repo: PaperRepository,
    session: Any,
    entry: FamilyFile,
    overrides: dict[str, str],
    deps: IngestDeps,
    report: dict,
    os_client: Any,
) -> None:
    """Apply the per-file state machine and record the outcome in ``report``."""
    doc_id = resolve_doc_id(entry.path, entry.profile, entry.domain, overrides)

    try:
        sha = file_sha256(entry.path)
    except Exception as exc:
        report["failed"].append({"file": entry.rel_path, "error": f"hash failed: {exc}"})
        return

    # Another arxiv_id already stores this exact content: skip it, never
    # create a second row and never touch the existing one's path or hash.
    duplicate = repo.get_by_content_hash(sha, exclude_arxiv_id=doc_id)
    if duplicate is not None:
        report["duplicates"].append({"file": entry.rel_path, "doc_id": doc_id, "of": duplicate.arxiv_id})
        return

    paper = repo.get_by_arxiv_id(doc_id)
    if paper is not None and getattr(paper, "source", None) != "local":
        report["failed"].append(
            {
                "file": entry.rel_path,
                "doc_id": doc_id,
                "error": f"doc id belongs to a source={getattr(paper, 'source', None)} row",
            }
        )
        return

    # The folder's domain must end up in the row's tags. Postgres merges
    # domains on upsert and OpenSearch copies them onto every chunk, so a
    # file that lands in a domain its row does not carry yet is re-ingested
    # (the union keeps the old tag too). A move inside a domain the row
    # already has stays a path-only update.
    domain_missing = paper is not None and entry.domain not in (getattr(paper, "domains", None) or [])

    if paper is not None and getattr(paper, "content_hash", None) == sha and not domain_missing:
        if getattr(paper, "source_path", None) != entry.rel_path:
            # Same document, new folder in a domain it already has: path only.
            paper.source_path = entry.rel_path
            repo.update(paper)
            report["moved"].append(doc_id)
        else:
            report["skipped"].append(doc_id)
        return

    if paper is not None and not getattr(paper, "content_hash", None) and not domain_missing:
        # Hand-ingested before hashes existed: adopt it — but only when the
        # index already holds chunks for this id. Zero chunks means the row
        # was never successfully indexed (failed manual ingest, a crash
        # between upsert and hash save, or an old unindexed row): leave the
        # hash empty and fall through to re-ingest it as a revision.
        chunks = os_client.count_chunks_by_arxiv_id(doc_id)
        if chunks is None:
            report["failed"].append(
                {
                    "file": entry.rel_path,
                    "doc_id": doc_id,
                    "stage": "adoption_index_check",
                    "error": "chunk count query failed; not adopting",
                }
            )
            return
        if chunks > 0:
            paper.content_hash = sha
            paper.source_path = entry.rel_path
            repo.update(paper)
            report["adopted"].append(doc_id)
            return

    is_new = paper is None
    if is_new:
        outcome = "ingested"
    elif getattr(paper, "content_hash", None) == CONTENT_HASH_RETRY:
        outcome = "retried"  # sentinel from an earlier incomplete index
    elif getattr(paper, "content_hash", None) == sha:
        outcome = "moved"  # same content, re-ingested only to add the new domain tag
    else:
        outcome = "revised"

    # Re-ingesting an existing row must not replace its curated metadata with
    # values derived from the file (a title would become the file name). The
    # abstract is re-derived on purpose: the content may have changed.
    curated: dict = {}
    if paper is not None:
        if getattr(paper, "title", None):
            curated["title"] = paper.title
        if getattr(paper, "authors", None):
            curated["authors"] = ", ".join(paper.authors)
        published = getattr(paper, "published_date", None)
        if published is not None:
            curated["published_date"] = published.isoformat() if hasattr(published, "isoformat") else str(published)

    try:
        result = await ingest_document(
            entry.path,
            doc_id,
            entry.profile,
            [entry.domain],
            session=session,
            deps=deps,
            **curated,
        )
    except Exception as exc:
        result = {"status": "error", "error": str(exc)}

    status = result.get("status")
    if status == "skipped_size":
        # Over pdf_parser.max_file_size_mb: reported, no hash, task does not fail.
        report["skipped_size"].append(entry.rel_path)
        return
    if status == "indexed":
        # Hash and path are stored only after the indexer's read-back says
        # success, so a failure is retried by the next run.
        stored = repo.get_by_arxiv_id(doc_id)
        if stored is not None:
            stored.content_hash = sha
            stored.source_path = entry.rel_path
            repo.update(stored)
        report[outcome].append(doc_id)
    else:
        # Not done. A failed revision of a row that holds a real sha256 keeps
        # it — that hash already makes the next run retry. Any row left with
        # an EMPTY hash gets the retry sentinel: a brand-new file, and also an
        # existing row that was re-ingested because it had zero chunks. The
        # seed and adoption only touch an empty hash, so without the sentinel
        # a partial index (mixed_chunks) could be seeded or adopted as if the
        # document were complete. skipped_size returned earlier.
        report["failed"].append(
            {
                "file": entry.rel_path,
                "doc_id": doc_id,
                "status": result.get("status"),
                "error": result.get("error"),
            }
        )
        stored = repo.get_by_arxiv_id(doc_id)
        if stored is not None and not getattr(stored, "content_hash", None):
            stored.content_hash = CONTENT_HASH_RETRY
            stored.source_path = entry.rel_path
            repo.update(stored)


def _colliding_doc_ids(entries: Sequence[FamilyFile], overrides: dict[str, str]) -> dict[str, list[str]]:
    """Doc ids that more than one file resolves to, with those files' paths.

    ``derive_doc_id`` does not include the domain for the scientific family,
    so ``scientific/a/notes.md`` and ``scientific/b/notes.md`` both become
    ``notes``; an override can also map two files to one id by mistake.
    """
    by_id: dict[str, list[str]] = {}
    for entry in entries:
        doc_id = resolve_doc_id(entry.path, entry.profile, entry.domain, overrides)
        by_id.setdefault(doc_id, []).append(entry.rel_path)
    return {doc_id: files for doc_id, files in by_id.items() if len(files) > 1}


async def run_family_directory_ingestion(
    ingest_root: Path,
    *,
    profiles: Sequence[str] = FAMILY_DIRECTORY_PROFILES,
    ids_file: Optional[Path] = None,
    deps: Optional[IngestDeps] = None,
) -> dict:
    """One family-directory run: seed legacy hashes, then walk the layout.

    Per-file failures are collected in ``report["failed"]`` and never abort
    the siblings; the DAG task fails at the end when that list is non-empty.
    A file whose stored sha256 came from a success or an adoption is skipped
    and never re-embedded. A file marked with the retry sentinel
    (:data:`CONTENT_HASH_RETRY`) is re-embedded on purpose until it succeeds.
    """
    deps = deps or DEFAULT_DEPS
    ingest_root = Path(ingest_root)
    report = _empty_report(ingest_root, profiles)

    if not ingest_root.is_dir():
        report["failed"].append({"error": f"ingest root not found: {ingest_root}"})
        report["noop"] = False
        return report

    ids_path = Path(ids_file) if ids_file else default_ingest_ids_path()
    if not ids_path.exists():
        # Without the manifest every id would silently fall back to the
        # derived one — exactly the duplication the file exists to prevent.
        report["failed"].append(
            {
                "error": (
                    f"doc id overrides not found: {ids_path} — the config mount is missing; "
                    "recreate the container with: docker compose up -d airflow"
                )
            }
        )
        report["noop"] = False
        return report
    overrides = load_doc_id_overrides(ids_path)

    database = deps.make_database()
    os_client = deps.make_opensearch_client()
    with database.get_session() as session:
        repo = deps.paper_repository(session)
        _seed_local_file_hashes(repo, ingest_root, report, os_client)
        entries = list(iter_family_files(ingest_root, profiles))
        colliding = _colliding_doc_ids(entries, overrides)
        for entry in entries:
            report["files_seen"] += 1
            doc_id = resolve_doc_id(entry.path, entry.profile, entry.domain, overrides)
            if doc_id in colliding:
                # Two files resolving to one id would overwrite each other on
                # every run (each looks like a revision of the other). Neither
                # is ingested until config/ingest_ids.yaml gives them distinct ids.
                others = [f for f in colliding[doc_id] if f != entry.rel_path]
                report["failed"].append(
                    {
                        "file": entry.rel_path,
                        "doc_id": doc_id,
                        "stage": "id_collision",
                        "error": (
                            f"doc id {doc_id!r} also resolved for {', '.join(others)}; "
                            "add distinct entries to config/ingest_ids.yaml"
                        ),
                    }
                )
                continue
            try:
                await _ingest_family_file(repo, session, entry, overrides, deps, report, os_client)
            except Exception as exc:  # last resort: never lose the siblings
                logger.error("Family ingest failed for %s: %s", entry.rel_path, exc)
                report["failed"].append({"file": entry.rel_path, "error": str(exc)})

    # "Nothing to do" only when the run saw files and every one was already
    # done: plain skips don't count, but findings worth reporting (duplicates,
    # missing seed files, oversized skips, failures) do.
    report["noop"] = not any(
        [
            report["ingested"],
            report["revised"],
            report["retried"],
            report["moved"],
            report["adopted"],
            report["seeded"],
            report["failed"],
            report["skipped_size"],
            report["seed_missing"],
            report["duplicates"],
        ]
    )
    return report


def summarize_report(report: dict) -> str:
    """Short human-readable run report: counts plus which ids where useful."""
    if report.get("noop"):
        return f"family_directory_ingestion: nothing to do ({report.get('files_seen', 0)} file(s) seen, all unchanged)"
    parts = [
        f"ingested={len(report['ingested'])}",
        f"revised={len(report['revised'])}",
        f"retried={len(report['retried'])}",
        f"moved={len(report['moved'])}",
        f"skipped={len(report['skipped'])}",
        f"duplicates={len(report['duplicates'])}",
        f"missing={len(report['seed_missing'])}",
        f"adopted={len(report['adopted'])}",
        f"skipped_size={len(report['skipped_size'])}",
        f"failed={len(report['failed'])}",
        f"seeded={report.get('seeded', 0)}",
    ]
    lines = ["family_directory_ingestion: " + " ".join(parts)]
    for dup in report["duplicates"]:
        lines.append(f"  duplicate {dup['file']} -> same content as {dup['of']}")
    for miss in report["seed_missing"]:
        lines.append(f"  missing file for {miss['arxiv_id']} ({miss['path']})")
    for fail in report["failed"]:
        detail = fail.get("error") or fail.get("status") or "unknown"
        lines.append(f"  failed {fail.get('file') or fail.get('arxiv_id')}: {detail}")
    return "\n".join(lines)
