"""Unit tests for src/services/ingestion/local.py and the family directory run.

Everything runs against tmp_path directories and in-memory fakes: no Postgres,
no OpenSearch, no Jina, no real PDF parser.
"""

import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.schemas.pdf_parser.models import PaperSection, ParserType, PdfContent
from src.services.ingestion import local

# --- Fakes -------------------------------------------------------------------


class FakeRepo:
    """In-memory stand-in for PaperRepository (lookup, upsert, update, delete)."""

    def __init__(self, papers=()):
        self.papers = {p.arxiv_id: p for p in papers}
        self.upsert_calls = []

    def get_by_arxiv_id(self, arxiv_id):
        return self.papers.get(arxiv_id)

    def get_by_content_hash(self, content_hash, exclude_arxiv_id=None):
        for p in self.papers.values():
            if getattr(p, "content_hash", None) == content_hash and p.arxiv_id != exclude_arxiv_id:
                return p
        return None

    def get_local_papers_missing_content_hash(self):
        return [p for p in self.papers.values() if getattr(p, "source", None) == "local" and not getattr(p, "content_hash", None)]

    def upsert(self, paper_create):
        self.upsert_calls.append(paper_create)
        data = paper_create.model_dump(exclude_unset=True)
        existing = self.papers.get(data["arxiv_id"])
        if existing is not None:
            for key, value in data.items():
                if key != "domains":
                    setattr(existing, key, value)
            merged = list(getattr(existing, "domains", None) or [])
            for tag in data.get("domains") or []:
                if tag not in merged:
                    merged.append(tag)
            existing.domains = merged
            return existing
        paper = SimpleNamespace(**{**data, "id": f"id-{data['arxiv_id']}", "content_hash": None, "source_path": None})
        self.papers[paper.arxiv_id] = paper
        return paper

    def update(self, paper):
        return paper


#: Domains the fixture folders use. A stored row normally already carries the
#: tag of the folder it was ingested from, so make_paper defaults to these.
FIXTURE_DOMAINS = ["synthetic-population", "irs-2025", "faa-curator"]


def make_paper(
    arxiv_id,
    *,
    source="local",
    content_hash=None,
    source_path=None,
    pdf_url="file:///nowhere/x.pdf",
    domains=None,
    title=None,
    authors=None,
    published_date=None,
):
    return SimpleNamespace(
        id=f"id-{arxiv_id}",
        arxiv_id=arxiv_id,
        source=source,
        content_hash=content_hash,
        source_path=source_path,
        pdf_url=pdf_url,
        domains=list(FIXTURE_DOMAINS if domains is None else domains),
        title=title,
        authors=authors,
        published_date=published_date,
    )


def fake_settings(max_file_size_mb=20, max_pages=50):
    return SimpleNamespace(
        pdf_parser=SimpleNamespace(
            max_file_size_mb=max_file_size_mb,
            max_pages=max_pages,
            do_ocr=False,
            do_table_structure=True,
        )
    )


def pdf_content():
    return PdfContent(
        sections=[PaperSection(title="Section A", content="lorem ipsum " * 60)],
        raw_text="raw text " * 100,
        references=[],
        parser_used=ParserType.DOCLING,
        metadata={"source": "docling"},
    )


class FakePDFParserService:
    """Stand-in for PDFParserService: records instances, returns canned content."""

    instances = []

    def __init__(self, content=None, error=None, **kwargs):
        self.kwargs = kwargs
        self.parse_pdf = AsyncMock(side_effect=error, return_value=content)
        FakePDFParserService.instances.append(self)

    @classmethod
    def reset(cls):
        cls.instances = []

    @classmethod
    def make(cls, content=None, error=None):
        def factory(**kwargs):
            return cls(content=content, error=error, **kwargs)

        return factory


class FakeOpenSearchClient:
    """Stand-in for OpenSearchClient: chunk counts + setup_indices spy."""

    def __init__(self, counts=None, count_error=False):
        self.counts = counts or {}
        self.count_error = count_error
        self.count_calls = []
        self.setup_indices = MagicMock()

    def count_chunks_by_arxiv_id(self, arxiv_id):
        self.count_calls.append(arxiv_id)
        if self.count_error:
            return None  # same contract as the real client: None = read failed
        return self.counts.get(arxiv_id, 0)


def build_deps(
    repo,
    *,
    index_status="success",
    index_side_effect=None,
    settings=None,
    parser_factory=None,
    chunk_counts=None,
    count_error=False,
):
    database = MagicMock()
    session = MagicMock()
    database.get_session.return_value.__enter__.return_value = session

    indexing_service = MagicMock()
    if index_side_effect is not None:
        indexing_service.index_papers_batch = AsyncMock(side_effect=index_side_effect)
    else:
        indexing_service.index_papers_batch = AsyncMock(
            return_value={
                "statuses": [index_status],
                "total_chunks_indexed": 3 if index_status == "success" else 0,
                "total_errors": 0 if index_status == "success" else 1,
            }
        )
    opensearch_client = FakeOpenSearchClient(counts=chunk_counts, count_error=count_error)

    deps = local.IngestDeps(
        make_database=lambda: database,
        paper_repository=lambda _session: repo,
        make_opensearch_client=lambda: opensearch_client,
        make_indexing_service=lambda: indexing_service,
        get_settings=lambda: settings or fake_settings(),
        pdf_parser_service=parser_factory or FakePDFParserService.make(content=pdf_content()),
    )
    return deps, indexing_service, opensearch_client


async def run(root, repo, **kwargs):
    deps, indexing_service, opensearch_client = build_deps(repo, **kwargs)
    report = await local.run_family_directory_ingestion(Path(root), deps=deps)
    return report, indexing_service, opensearch_client


def domain_dir(root, profile="scientific", domain="synthetic-population"):
    d = Path(root) / profile / domain
    d.mkdir(parents=True, exist_ok=True)
    return d


# --- Helpers -----------------------------------------------------------------


def test_file_sha256_matches_hashlib(tmp_path):
    f = tmp_path / "a.bin"
    f.write_bytes(b"hello world" * 1000)
    assert local.file_sha256(f) == hashlib.sha256(b"hello world" * 1000).hexdigest()


def test_exceeds_max_file_size(tmp_path):
    f = tmp_path / "big.bin"
    f.write_bytes(b"x" * 2048)
    assert local.exceeds_max_file_size(f, 1) is False  # 2KB < 1MB
    assert local.exceeds_max_file_size(f, 0) is True


def test_load_doc_id_overrides_missing_file_is_empty(tmp_path):
    assert local.load_doc_id_overrides(tmp_path / "missing.yaml") == {}


def test_load_doc_id_overrides_and_resolve_doc_id(tmp_path):
    ids = tmp_path / "ids.yaml"
    ids.write_text("'operational/irs-2025/p596.pdf': 'irs:p596-2025'\n")
    overrides = local.load_doc_id_overrides(ids)
    assert overrides == {"operational/irs-2025/p596.pdf": "irs:p596-2025"}
    # override wins over the derived id
    assert local.resolve_doc_id(Path("p596.pdf"), "operational", "irs-2025", overrides) == "irs:p596-2025"
    # no entry -> derived id
    assert local.resolve_doc_id(Path("p17.pdf"), "operational", "irs-2025", overrides) == "irs:p17"


def test_default_ingest_ids_file_has_the_three_curated_entries():
    overrides = local.load_doc_id_overrides()
    assert overrides["scientific/synthetic-population/Methodology_to_match_distributions_of_both_househo.pdf"] == "ye-2009-ipu"
    assert overrides["operational/irs-2025/p596.pdf"] == "irs:p596-2025"
    assert overrides["operational/irs-2025/i1040sf.pdf"] == "irs:i1040sf-2025"


def test_translate_file_url_host_and_container_paths(tmp_path):
    root = tmp_path / "ingest_pdfs"
    host = "file:///home/federico/Projects/Agentic-Research-Assistant/data/ingest_pdfs/operational/p596.pdf"
    candidate, rel = local.translate_file_url(host, root)
    assert candidate == root / "operational" / "p596.pdf"
    assert rel == "operational/p596.pdf"

    container = "file:///opt/airflow/data/ingest_pdfs/scientific/x.md"
    candidate, rel = local.translate_file_url(container, root)
    assert candidate == root / "scientific" / "x.md"
    assert rel == "scientific/x.md"


def test_translate_file_url_ignores_non_marker_urls(tmp_path):
    root = tmp_path
    assert local.translate_file_url("file:///docs/ingestion/curator-protocols/faa/edct.yaml", root) is None
    assert local.translate_file_url("https://arxiv.org/pdf/1706.03762.pdf", root) is None
    assert local.translate_file_url(None, root) is None
    assert local.translate_file_url("", root) is None
    # traversal attempt is refused
    assert local.translate_file_url("file:///home/x/data/ingest_pdfs/../escape.pdf", root) is None


def test_iter_family_files_only_reads_two_level_layout(tmp_path):
    d = domain_dir(tmp_path)
    for name in ("a.pdf", "b.md", "c.yaml", "d.yml", "skip.txt", ".hidden.pdf"):
        (d / name).write_text("x")
    (d / "nested").mkdir()
    (d / "nested" / "deep.pdf").write_text("x")
    (tmp_path / "scientific" / "flat.pdf").write_text("x")  # old flat layout: ignored
    domain_dir(tmp_path, "operational", "irs-2025").joinpath("p17.pdf").write_text("x")
    (tmp_path / "not-a-family" / "whatever.pdf").parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / "not-a-family" / "whatever.pdf").write_text("x")
    (tmp_path / "scientific" / ".secret").mkdir()
    (tmp_path / "scientific" / ".secret" / "hidden.pdf").write_text("x")

    rels = sorted(f.rel_path for f in local.iter_family_files(tmp_path))
    assert rels == [
        "operational/irs-2025/p17.pdf",
        "scientific/synthetic-population/a.pdf",
        "scientific/synthetic-population/b.md",
        "scientific/synthetic-population/c.yaml",
        "scientific/synthetic-population/d.yml",
    ]


def test_summarize_report_noop_and_details():
    report = local._empty_report(Path("/x"), ["scientific"])
    assert "nothing to do" in local.summarize_report(report)

    report["noop"] = False
    report["duplicates"] = [{"file": "a/b.pdf", "doc_id": "b", "of": "other-id"}]
    report["seed_missing"] = [{"arxiv_id": "old", "path": "gone.pdf"}]
    report["failed"] = [{"file": "c.pdf", "status": "index_failed"}]
    text = local.summarize_report(report)
    assert "duplicate a/b.pdf -> same content as other-id" in text
    assert "missing file for old (gone.pdf)" in text
    assert "failed c.pdf: index_failed" in text


# --- The run -----------------------------------------------------------------


@pytest.mark.asyncio
async def test_missing_ingest_root_fails_fast(tmp_path):
    report, indexing_service, _ = await run(tmp_path / "does-not-exist", FakeRepo())
    assert report["failed"] and "ingest root not found" in report["failed"][0]["error"]
    assert report["noop"] is False
    indexing_service.index_papers_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_empty_directories_report_noop(tmp_path):
    domain_dir(tmp_path)
    repo = FakeRepo()
    report, indexing_service, _ = await run(tmp_path, repo)
    assert report["noop"] is True
    assert report["files_seen"] == 0
    indexing_service.index_papers_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_new_file_is_ingested_and_hash_stored(tmp_path):
    d = domain_dir(tmp_path)
    md = d / "notes.md"
    md.write_text("# Notes\n\n" + "lorem ipsum " * 40)
    repo = FakeRepo()

    report, indexing_service, opensearch_client = await run(tmp_path, repo)

    assert report["ingested"] == ["notes"]
    assert report["noop"] is False
    paper = repo.papers["notes"]
    assert paper.source == "local"
    assert paper.content_hash == local.file_sha256(md)
    assert paper.source_path == "scientific/synthetic-population/notes.md"
    assert "synthetic-population" in paper.domains and "notes" in paper.domains
    indexing_service.index_papers_batch.assert_awaited_once()
    opensearch_client.setup_indices.assert_called_once_with(force=False)


@pytest.mark.asyncio
async def test_unchanged_file_is_skipped(tmp_path):
    d = domain_dir(tmp_path)
    md = d / "notes.md"
    md.write_text("same content")
    sha = local.file_sha256(md)
    rel = "scientific/synthetic-population/notes.md"
    repo = FakeRepo([make_paper("notes", content_hash=sha, source_path=rel)])

    report, indexing_service, _ = await run(tmp_path, repo)

    assert report["skipped"] == ["notes"]
    assert report["noop"] is True  # nothing changed
    assert repo.upsert_calls == []
    indexing_service.index_papers_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_changed_content_is_revised(tmp_path):
    d = domain_dir(tmp_path)
    md = d / "notes.md"
    md.write_text("v2 content " * 30)
    rel = "scientific/synthetic-population/notes.md"
    repo = FakeRepo([make_paper("notes", content_hash="0" * 64, source_path=rel)])

    report, indexing_service, _ = await run(tmp_path, repo)

    assert report["revised"] == ["notes"]
    assert repo.papers["notes"].content_hash == local.file_sha256(md)
    indexing_service.index_papers_batch.assert_awaited_once()


@pytest.mark.asyncio
async def test_failed_file_keeps_no_hash_and_sibling_survives(tmp_path):
    d = domain_dir(tmp_path)
    (d / "a-bad.pdf").write_bytes(b"%PDF-1.4 fake")
    (d / "b-good.md").write_text("good content " * 30)
    repo = FakeRepo()

    index_side_effect = [
        {"statuses": ["failed"], "total_chunks_indexed": 0, "total_errors": 1},
        {"statuses": ["success"], "total_chunks_indexed": 3, "total_errors": 0},
    ]
    report, indexing_service, _ = await run(tmp_path, repo, index_side_effect=index_side_effect)

    assert [f["file"] for f in report["failed"]] == ["scientific/synthetic-population/a-bad.pdf"]
    assert report["ingested"] == ["b-good"]
    # the failed file's row stays with the retry sentinel (never an empty
    # hash that seed/adoption could mistake for a complete index)
    assert "a-bad" in repo.papers
    assert repo.papers["a-bad"].content_hash == local.CONTENT_HASH_RETRY
    # the sibling kept its hash
    assert repo.papers["b-good"].content_hash == local.file_sha256(d / "b-good.md")
    assert indexing_service.index_papers_batch.await_count == 2


@pytest.mark.asyncio
async def test_parse_error_fails_file_without_row(tmp_path):
    FakePDFParserService.reset()
    d = domain_dir(tmp_path)
    (d / "bad.pdf").write_bytes(b"%PDF-1.4 fake")
    (d / "good.md").write_text("good content " * 30)
    repo = FakeRepo()
    parser_factory = FakePDFParserService.make(error=RuntimeError("docling exploded"))

    report, _, _ = await run(tmp_path, repo, parser_factory=parser_factory)

    assert [f.get("status") for f in report["failed"]] == ["parse_error"]
    assert report["ingested"] == ["good"]
    assert "bad" not in repo.papers


@pytest.mark.asyncio
async def test_index_failure_row_stays_and_is_retried_next_run(tmp_path):
    d = domain_dir(tmp_path)
    md = d / "notes.md"
    md.write_text("retry me " * 30)
    repo = FakeRepo()

    deps, _, _ = build_deps(repo, index_side_effect=[{"statuses": ["failed"], "total_chunks_indexed": 0, "total_errors": 1}])
    first = await local.run_family_directory_ingestion(tmp_path, deps=deps)
    assert first["failed"]
    # the row is kept with the retry sentinel: no delete, next run re-ingests
    assert "notes" in repo.papers
    assert repo.papers["notes"].content_hash == local.CONTENT_HASH_RETRY

    second, _, _ = await run(tmp_path, repo)  # default success
    # sentinel -> adoption is skipped -> re-ingested and reported as a retry
    assert second["retried"] == ["notes"]
    assert repo.papers["notes"].content_hash == local.file_sha256(md)


@pytest.mark.asyncio
@pytest.mark.parametrize("index_state", ["mixed_chunks", "failed_no_write", "failed"])
async def test_new_file_incomplete_index_gets_retry_sentinel(tmp_path, index_state):
    """A new file whose index write did not fully succeed gets the retry
    sentinel: seed and adoption leave it alone and the next run re-ingests
    it as a retry, never adopting the partial index."""
    # ingest root contains data/ingest_pdfs so pdf_url carries the marker and
    # the seed step would find the file if the hash were left empty.
    root = tmp_path / "data" / "ingest_pdfs"
    d = root / "scientific" / "synthetic-population"
    d.mkdir(parents=True)
    md = d / "notes.md"
    md.write_text("retry me " * 30)
    repo = FakeRepo()

    deps, _, _ = build_deps(repo, index_status=index_state)
    first = await local.run_family_directory_ingestion(root, deps=deps)

    assert first["failed"]
    paper = repo.papers["notes"]
    assert paper.content_hash == local.CONTENT_HASH_RETRY
    assert paper.source_path == "scientific/synthetic-population/notes.md"

    # next run: the sentinel is not an empty hash, so neither the seed nor
    # the adoption index check runs — the file is re-ingested as a retry
    second, indexing_service, os_client = await run(root, repo, chunk_counts={"notes": 5})

    assert second["retried"] == ["notes"]
    assert second["adopted"] == [] and second["seeded"] == 0
    assert os_client.count_calls == []
    assert repo.papers["notes"].content_hash == local.file_sha256(md)
    indexing_service.index_papers_batch.assert_awaited_once()


@pytest.mark.asyncio
async def test_new_file_parse_error_leaves_no_row_and_retries_as_new(tmp_path):
    """Parse errors happen before the upsert, so there is no row to mark:
    the next run ingests the file as new, not as a retry."""
    FakePDFParserService.reset()
    d = domain_dir(tmp_path)
    pdf = d / "bad.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    repo = FakeRepo()
    parser_factory = FakePDFParserService.make(error=RuntimeError("docling exploded"))

    first, _, _ = await run(tmp_path, repo, parser_factory=parser_factory)

    assert first["failed"]
    assert "bad" not in repo.papers  # no row, no sentinel

    second, _, _ = await run(tmp_path, repo)  # default success
    assert second["ingested"] == ["bad"]
    assert second["retried"] == []
    assert repo.papers["bad"].content_hash == local.file_sha256(pdf)


@pytest.mark.asyncio
async def test_revision_failure_keeps_old_hash_and_retries(tmp_path):
    d = domain_dir(tmp_path)
    md = d / "notes.md"
    md.write_text("new content " * 30)
    rel = "scientific/synthetic-population/notes.md"
    old_sha = "f" * 64
    repo = FakeRepo([make_paper("notes", content_hash=old_sha, source_path=rel)])

    deps, _, _ = build_deps(
        repo, index_side_effect=[{"statuses": ["mixed_chunks"], "total_chunks_indexed": 0, "total_errors": 1}]
    )
    first = await local.run_family_directory_ingestion(tmp_path, deps=deps)
    assert first["failed"]
    # a failed revision keeps its real hash — never the retry sentinel —
    # which already makes the next run retry it as a revision
    assert repo.papers["notes"].content_hash == old_sha
    assert repo.papers["notes"].content_hash != local.CONTENT_HASH_RETRY

    second, _, _ = await run(tmp_path, repo)
    assert second["revised"] == ["notes"]
    assert second["retried"] == []
    assert repo.papers["notes"].content_hash == local.file_sha256(md)


@pytest.mark.asyncio
async def test_config_id_override_wins_over_derived(tmp_path):
    FakePDFParserService.reset()
    d = domain_dir(tmp_path, "operational", "irs-2025")
    (d / "p596.pdf").write_bytes(b"%PDF-1.4 fake")
    repo = FakeRepo()

    # The real config/ingest_ids.yaml maps this file to irs:p596-2025; the
    # derived id would be irs:p596.
    report, _, _ = await run(tmp_path, repo)

    assert report["ingested"] == ["irs:p596-2025"]
    assert "irs:p596-2025" in repo.papers
    assert "irs:p596" not in repo.papers


@pytest.mark.asyncio
async def test_same_content_under_other_id_is_duplicate(tmp_path):
    d = domain_dir(tmp_path)
    md = d / "copy.md"
    md.write_text("duplicated content " * 20)
    sha = local.file_sha256(md)
    repo = FakeRepo([make_paper("existing-doc", content_hash=sha, source_path="other/place.md")])

    report, indexing_service, _ = await run(tmp_path, repo)

    assert report["duplicates"] == [{"file": "scientific/synthetic-population/copy.md", "doc_id": "copy", "of": "existing-doc"}]
    assert "copy" not in repo.papers
    assert repo.upsert_calls == []
    indexing_service.index_papers_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_seed_fills_hash_from_host_file_url(tmp_path):
    # File outside the family layout so the walk ignores it: pure seed case.
    loose = tmp_path / "loose"
    loose.mkdir()
    f = loose / "p596.pdf"
    f.write_bytes(b"%PDF-1.4 fake")
    sha = local.file_sha256(f)
    paper = make_paper(
        "old-doc",
        pdf_url="file:///home/federico/Projects/Agentic-Research-Assistant/data/ingest_pdfs/loose/p596.pdf",
    )
    repo = FakeRepo([paper])

    report, indexing_service, os_client = await run(tmp_path, repo, chunk_counts={"old-doc": 7})

    assert report["seeded"] == 1
    assert report["seed_missing"] == []
    assert paper.content_hash == sha
    assert paper.source_path == "loose/p596.pdf"
    assert os_client.count_calls == ["old-doc"]
    indexing_service.index_papers_batch.assert_not_awaited()
    assert repo.upsert_calls == []


@pytest.mark.asyncio
async def test_seed_skips_row_with_zero_chunks(tmp_path):
    """A local row whose index has no chunks was never indexed: no hash saved."""
    loose = tmp_path / "loose"
    loose.mkdir()
    (loose / "p596.pdf").write_bytes(b"%PDF-1.4 fake")
    paper = make_paper(
        "old-doc",
        pdf_url="file:///home/x/data/ingest_pdfs/loose/p596.pdf",
    )
    repo = FakeRepo([paper])

    report, _, os_client = await run(tmp_path, repo)  # counts default to 0

    assert report["seeded"] == 0
    assert report["seed_missing"] == []
    assert report["failed"] == []
    assert paper.content_hash is None
    assert os_client.count_calls == ["old-doc"]


@pytest.mark.asyncio
async def test_seed_index_check_failure_is_reported(tmp_path):
    loose = tmp_path / "loose"
    loose.mkdir()
    (loose / "p596.pdf").write_bytes(b"%PDF-1.4 fake")
    paper = make_paper(
        "old-doc",
        pdf_url="file:///home/x/data/ingest_pdfs/loose/p596.pdf",
    )
    repo = FakeRepo([paper])

    report, _, _ = await run(tmp_path, repo, count_error=True)

    assert report["seeded"] == 0
    assert report["failed"] and report["failed"][0]["stage"] == "seed_index_check"
    assert paper.content_hash is None


@pytest.mark.asyncio
async def test_seed_reports_missing_file_and_keeps_hash_empty(tmp_path):
    paper = make_paper(
        "old-doc",
        pdf_url="file:///home/x/data/ingest_pdfs/operational/gone.pdf",
    )
    repo = FakeRepo([paper])

    report, _, _ = await run(tmp_path, repo)

    assert report["seeded"] == 0
    assert report["seed_missing"] == [{"arxiv_id": "old-doc", "path": "operational/gone.pdf"}]
    assert paper.content_hash is None


@pytest.mark.asyncio
async def test_seed_ignores_urls_without_marker(tmp_path):
    papers = [
        make_paper("id-docs", pdf_url="file:///docs/ingestion/curator-protocols/faa/edct.yaml"),
        make_paper("id-arxiv", pdf_url="https://arxiv.org/pdf/1706.03762.pdf"),
    ]
    repo = FakeRepo(papers)

    report, _, _ = await run(tmp_path, repo)

    assert report["seeded"] == 0
    assert report["seed_missing"] == []
    assert all(p.content_hash is None for p in papers)


@pytest.mark.asyncio
async def test_seed_never_overwrites_stored_hash(tmp_path):
    paper = make_paper(
        "hashed",
        content_hash="a" * 64,
        source_path="old/place.pdf",
        pdf_url="file:///home/x/data/ingest_pdfs/operational/missing.pdf",
    )
    repo = FakeRepo([paper])
    # Force the query to return it anyway: the per-paper guard must still skip.
    repo.get_local_papers_missing_content_hash = lambda: [paper]

    report, _, _ = await run(tmp_path, repo)

    assert report["seeded"] == 0
    assert report["seed_missing"] == []
    assert paper.content_hash == "a" * 64
    assert paper.source_path == "old/place.pdf"


@pytest.mark.asyncio
async def test_empty_hash_local_row_is_adopted(tmp_path):
    d = domain_dir(tmp_path, "operational", "irs-2025")
    pdf = d / "p596.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    # Row exists from a manual ingest before hashes existed; config maps the id.
    repo = FakeRepo([make_paper("irs:p596-2025")])

    report, indexing_service, os_client = await run(tmp_path, repo, chunk_counts={"irs:p596-2025": 12})

    assert report["adopted"] == ["irs:p596-2025"]
    paper = repo.papers["irs:p596-2025"]
    assert paper.content_hash == local.file_sha256(pdf)
    assert paper.source_path == "operational/irs-2025/p596.pdf"
    assert os_client.count_calls == ["irs:p596-2025"]
    # adoption does not re-embed or rewrite the row
    indexing_service.index_papers_batch.assert_not_awaited()
    assert repo.upsert_calls == []


@pytest.mark.asyncio
async def test_empty_hash_row_with_zero_chunks_is_reingested(tmp_path):
    """Empty hash + no chunks in the index -> not adopted, re-ingested."""
    d = domain_dir(tmp_path, "operational", "irs-2025")
    pdf = d / "p596.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    repo = FakeRepo([make_paper("irs:p596-2025")])

    report, indexing_service, os_client = await run(tmp_path, repo)  # counts default to 0

    assert report["adopted"] == []
    assert report["revised"] == ["irs:p596-2025"]
    paper = repo.papers["irs:p596-2025"]
    assert paper.content_hash == local.file_sha256(pdf)
    assert paper.source_path == "operational/irs-2025/p596.pdf"
    assert os_client.count_calls == ["irs:p596-2025"]
    indexing_service.index_papers_batch.assert_awaited_once()


@pytest.mark.asyncio
async def test_empty_hash_row_reingest_that_fails_gets_retry_sentinel(tmp_path):
    """An existing row with an empty hash and zero chunks is re-ingested; if
    that re-ingest leaves a partial index, the row must get the sentinel too.
    Otherwise the next seed would find chunks and seal the incomplete index."""
    root = tmp_path / "data" / "ingest_pdfs"
    d = domain_dir(root, "operational", "irs-2025")
    pdf = d / "p596.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    repo = FakeRepo([make_paper("irs:p596-2025", pdf_url=f"file://{pdf}")])  # seed would find the file

    first, _, _ = await run(root, repo, index_status="mixed_chunks")  # count defaults to 0

    assert first["failed"]
    paper = repo.papers["irs:p596-2025"]
    assert paper.content_hash == local.CONTENT_HASH_RETRY
    assert paper.source_path == "operational/irs-2025/p596.pdf"

    # next run: chunks now exist, but the sentinel keeps seed and adoption away
    second, indexing_service, os_client = await run(root, repo, chunk_counts={"irs:p596-2025": 3})

    assert second["seeded"] == 0 and second["adopted"] == []
    assert second["retried"] == ["irs:p596-2025"]
    assert os_client.count_calls == []
    assert repo.papers["irs:p596-2025"].content_hash == local.file_sha256(pdf)
    indexing_service.index_papers_batch.assert_awaited_once()


@pytest.mark.asyncio
async def test_failed_revision_with_real_hash_keeps_it(tmp_path):
    """A row that already holds a real sha256 never gets the sentinel."""
    d = domain_dir(tmp_path, "operational", "irs-2025")
    pdf = d / "p596.pdf"
    pdf.write_bytes(b"%PDF-1.4 new content")
    repo = FakeRepo([make_paper("irs:p596-2025", content_hash="a" * 64, source_path="operational/irs-2025/p596.pdf")])

    report, _, _ = await run(tmp_path, repo, index_status="mixed_chunks")

    assert report["failed"]
    assert repo.papers["irs:p596-2025"].content_hash == "a" * 64


@pytest.mark.asyncio
async def test_adoption_index_check_failure_is_reported(tmp_path):
    d = domain_dir(tmp_path, "operational", "irs-2025")
    (d / "p596.pdf").write_bytes(b"%PDF-1.4 fake")
    repo = FakeRepo([make_paper("irs:p596-2025")])

    report, indexing_service, _ = await run(tmp_path, repo, count_error=True)

    assert report["adopted"] == []
    assert report["revised"] == [] and report["ingested"] == []
    assert report["failed"] and report["failed"][0]["stage"] == "adoption_index_check"
    assert repo.papers["irs:p596-2025"].content_hash is None
    indexing_service.index_papers_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_same_hash_new_path_is_moved_not_reindexed(tmp_path):
    d = domain_dir(tmp_path, "operational", "irs-2025")
    pdf = d / "p17.pdf"
    pdf.write_bytes(b"%PDF-1.4 fake")
    sha = local.file_sha256(pdf)
    # Same derived id (irs:p17), same content, recorded at the old location.
    repo = FakeRepo([make_paper("irs:p17", content_hash=sha, source_path="operational/p17.pdf")])

    report, indexing_service, _ = await run(tmp_path, repo)

    assert report["moved"] == ["irs:p17"]
    paper = repo.papers["irs:p17"]
    assert paper.source_path == "operational/irs-2025/p17.pdf"
    assert paper.content_hash == sha  # untouched
    indexing_service.index_papers_batch.assert_not_awaited()
    assert repo.upsert_calls == []


@pytest.mark.asyncio
async def test_missing_ingest_ids_fails_run_without_processing(tmp_path):
    d = domain_dir(tmp_path)
    (d / "notes.md").write_text("content " * 30)
    repo = FakeRepo()
    deps, indexing_service, _ = build_deps(repo)

    report = await local.run_family_directory_ingestion(tmp_path, ids_file=tmp_path / "missing.yaml", deps=deps)

    assert report["files_seen"] == 0
    assert report["noop"] is False
    assert report["failed"] and "docker compose up -d airflow" in report["failed"][0]["error"]
    assert repo.papers == {}
    indexing_service.index_papers_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_oversized_pdf_is_skipped_before_parser(tmp_path):
    FakePDFParserService.reset()
    d = domain_dir(tmp_path, "operational", "irs-2025")
    big = d / "huge.pdf"
    big.write_bytes(b"x" * (2 * 1024 * 1024))  # 2MB
    repo = FakeRepo()

    report, indexing_service, _ = await run(tmp_path, repo, settings=fake_settings(max_file_size_mb=1))

    assert report["skipped_size"] == ["operational/irs-2025/huge.pdf"]
    assert report["failed"] == []
    assert FakePDFParserService.instances == []  # parser never built
    assert "irs:huge" not in repo.papers  # no hash, no row: next run re-checks cheaply
    indexing_service.index_papers_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_profiles_param_limits_the_walk(tmp_path):
    domain_dir(tmp_path, "scientific", "synthetic-population").joinpath("s.md").write_text("s " * 50)
    domain_dir(tmp_path, "operational", "irs-2025").joinpath("o.md").write_text("o " * 50)
    repo = FakeRepo()
    deps, _, _ = build_deps(repo)

    report = await local.run_family_directory_ingestion(tmp_path, profiles=["operational"], deps=deps)

    assert report["ingested"] == ["irs:o"]
    assert "s" not in repo.papers


# --- Devin Review on PR #5: id collisions, domain moves, curated metadata ---


@pytest.mark.asyncio
async def test_same_file_name_in_two_domains_is_an_id_collision(tmp_path):
    """scientific/a/notes.md and scientific/b/notes.md both derive `notes`:
    neither is ingested, both are reported, nothing overwrites anything."""
    a = domain_dir(tmp_path, "scientific", "synthetic-population")
    b = domain_dir(tmp_path, "scientific", "knowledge-graphs")
    (a / "notes.md").write_text("first " * 30)
    (b / "notes.md").write_text("second " * 30)
    sibling = a / "other.md"
    sibling.write_text("independent " * 30)
    repo = FakeRepo()

    report, indexing_service, _ = await run(tmp_path, repo)

    collisions = [f for f in report["failed"] if f.get("stage") == "id_collision"]
    assert sorted(f["file"] for f in collisions) == [
        "scientific/knowledge-graphs/notes.md",
        "scientific/synthetic-population/notes.md",
    ]
    assert all(f["doc_id"] == "notes" for f in collisions)
    assert "notes" not in repo.papers
    # the colliding pair does not block an unrelated sibling
    assert report["ingested"] == ["other"]
    indexing_service.index_papers_batch.assert_awaited_once()


@pytest.mark.asyncio
async def test_override_resolves_a_name_collision(tmp_path):
    a = domain_dir(tmp_path, "scientific", "synthetic-population")
    b = domain_dir(tmp_path, "scientific", "knowledge-graphs")
    (a / "notes.md").write_text("first " * 30)
    (b / "notes.md").write_text("second " * 30)
    ids = tmp_path / "ids.yaml"
    ids.write_text("'scientific/knowledge-graphs/notes.md': kg-notes\n")
    repo = FakeRepo()
    deps, _, _ = build_deps(repo)

    report = await local.run_family_directory_ingestion(tmp_path, ids_file=ids, deps=deps)

    assert sorted(report["ingested"]) == ["kg-notes", "notes"]
    assert not report["failed"]


@pytest.mark.asyncio
async def test_unchanged_file_moved_to_a_new_domain_is_reingested_with_both_tags(tmp_path):
    """Same content, new domain folder: the tag must reach Postgres and the
    chunks, so it is re-ingested (domains are merged, the old one stays)."""
    d = domain_dir(tmp_path, "operational", "faa-curator")
    pdf = d / "p596.pdf"
    pdf.write_bytes(b"%PDF-1.4 same content")
    sha = local.file_sha256(pdf)
    repo = FakeRepo(
        [
            make_paper(
                "faa:p596",
                content_hash=sha,
                source_path="operational/irs-2025/p596.pdf",
                domains=["irs-2025", "faa:p596"],
            )
        ]
    )

    report, indexing_service, _ = await run(tmp_path, repo)

    assert report["moved"] == ["faa:p596"]
    indexing_service.index_papers_batch.assert_awaited_once()
    paper = repo.papers["faa:p596"]
    assert "faa-curator" in paper.domains and "irs-2025" in paper.domains
    assert paper.source_path == "operational/faa-curator/p596.pdf"
    assert paper.content_hash == sha


@pytest.mark.asyncio
async def test_move_inside_a_domain_the_row_has_is_path_only(tmp_path):
    d = domain_dir(tmp_path, "operational", "irs-2025")
    pdf = d / "p596.pdf"
    pdf.write_bytes(b"%PDF-1.4 same content")
    repo = FakeRepo(
        [
            make_paper(
                "irs:p596-2025",
                content_hash=local.file_sha256(pdf),
                source_path="operational/p596.pdf",
                domains=["irs-2025"],
            )
        ]
    )

    report, indexing_service, _ = await run(tmp_path, repo)

    assert report["moved"] == ["irs:p596-2025"]
    indexing_service.index_papers_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_adoption_into_a_domain_the_row_lacks_reingests(tmp_path):
    d = domain_dir(tmp_path, "operational", "irs-2025")
    (d / "p596.pdf").write_bytes(b"%PDF-1.4 fake")
    repo = FakeRepo([make_paper("irs:p596-2025", domains=["irs:p596-2025"])])

    report, indexing_service, os_client = await run(tmp_path, repo, chunk_counts={"irs:p596-2025": 54})

    assert report["adopted"] == []
    assert report["revised"] == ["irs:p596-2025"]
    assert os_client.count_calls == []  # never reached the adoption check
    assert "irs-2025" in repo.papers["irs:p596-2025"].domains
    indexing_service.index_papers_batch.assert_awaited_once()


@pytest.mark.asyncio
async def test_revision_keeps_curated_title_authors_and_date(tmp_path):
    """A revised file must not get its title replaced by the file name."""
    from datetime import datetime, timezone

    d = domain_dir(tmp_path, "scientific", "synthetic-population")
    md = d / "Methodology_to_match.md"
    md.write_text("# Intro\n\n" + "revised content " * 40)
    published = datetime(2009, 1, 1, tzinfo=timezone.utc)
    repo = FakeRepo(
        [
            make_paper(
                "ye-2009-ipu",
                content_hash="b" * 64,
                source_path="scientific/synthetic-population/Methodology_to_match.md",
                domains=["synthetic-population", "ye-2009-ipu"],
                title="Ye 2009 — Methodology to match distributions",
                authors=["Xin Ye", "Karthik Konduri"],
                published_date=published,
            )
        ]
    )
    ids = tmp_path / "ids.yaml"
    ids.write_text("'scientific/synthetic-population/Methodology_to_match.md': ye-2009-ipu\n")
    deps, _, _ = build_deps(repo)

    report = await local.run_family_directory_ingestion(tmp_path, ids_file=ids, deps=deps)

    assert report["revised"] == ["ye-2009-ipu"]
    paper = repo.papers["ye-2009-ipu"]
    assert paper.title == "Ye 2009 — Methodology to match distributions"
    assert paper.authors == ["Xin Ye", "Karthik Konduri"]
    assert paper.published_date == published
