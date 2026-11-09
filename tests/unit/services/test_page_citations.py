"""Unit tests for page provenance and per-chunk citations.

No network and no real PDF: Docling elements are faked with the shape this
version actually exposes (``prov`` is a list of items carrying a 1-based
``page_no``), which is what the parser reads.
"""

import json
import pathlib
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from pydantic import ValidationError
from src.schemas.api.citation import (
    Citation,
    citations_from_dicts,
    citations_from_hits,
    read_section,
    section_base_name,
    strip_chunk_header,
    truncate_snippet,
)
from src.schemas.indexing.models import ChunkMetadata
from src.schemas.pdf_parser.models import PaperSection, SectionBlock
from src.services.indexing.text_chunker import TextChunker
from src.services.opensearch.client import OpenSearchClient
from src.services.pdf_parser.docling import DoclingParser


def element(label: str, text: str, pages=()):
    """A stand-in for a Docling text element.

    Mirrors the real shape: ``label``, ``text`` and ``prov``, a list of
    provenance items each with a 1-based ``page_no``.
    """
    prov = [SimpleNamespace(page_no=p) for p in pages]
    return SimpleNamespace(label=label, text=text, prov=prov)


class TestParserReadsPageProvenance:
    """A Docling element with a page produces a section with that page."""

    def test_section_takes_pages_from_provenance(self):
        doc = SimpleNamespace(
            texts=[
                element("section_header", "Who Qualifies", pages=[7]),
                element("text", "You must meet the rules.", pages=[7]),
                element("text", "Your income must be below the limit.", pages=[8]),
            ]
        )

        sections = DoclingParser._sections_from_document(doc)

        assert len(sections) == 1
        assert sections[0].title == "Who Qualifies"
        assert sections[0].page_start == 7
        assert sections[0].page_end == 8

    def test_block_spans_are_recorded_per_element(self):
        doc = SimpleNamespace(
            texts=[
                element("section_header", "Rules", pages=[3]),
                element("text", "one two three", pages=[3]),
                element("text", "four five", pages=[4]),
            ]
        )

        blocks = DoclingParser._sections_from_document(doc)[0].blocks

        assert [(b.word_count, b.page_start, b.page_end) for b in blocks] == [(3, 3, 3), (2, 4, 4)]

    def test_element_spanning_two_pages_keeps_both(self):
        doc = SimpleNamespace(
            texts=[
                element("section_header", "Long", pages=[5]),
                element("text", "a paragraph across the break", pages=[5, 6]),
            ]
        )

        section = DoclingParser._sections_from_document(doc)[0]

        assert (section.page_start, section.page_end) == (5, 6)

    def test_block_without_provenance_inherits_the_last_page(self):
        doc = SimpleNamespace(
            texts=[
                element("section_header", "Mixed", pages=[2]),
                element("text", "has a page", pages=[2]),
                element("text", "no provenance at all", pages=[]),
            ]
        )

        section = DoclingParser._sections_from_document(doc)[0]

        assert section.page_start == 2
        assert section.page_end == 2
        assert len(section.blocks) == 2

    def test_no_provenance_anywhere_leaves_pages_unset(self):
        doc = SimpleNamespace(
            texts=[
                element("section_header", "Unknown", pages=[]),
                element("text", "body with no page", pages=[]),
            ]
        )

        section = DoclingParser._sections_from_document(doc)[0]

        assert section.page_start is None
        assert section.page_end is None

    def test_windows_append_to_one_document(self):
        """Windowed converts keep absolute pages and stay a single section list."""
        first = SimpleNamespace(texts=[element("section_header", "A", pages=[1]), element("text", "x", pages=[1])])
        second = SimpleNamespace(texts=[element("section_header", "B", pages=[26]), element("text", "y", pages=[26])])

        sections = DoclingParser._sections_from_document(first)
        DoclingParser._sections_from_document(second, sections)

        assert [s.title for s in sections] == ["A", "B"]
        assert [s.page_start for s in sections] == [1, 26]

    def test_memory_pressure_detection(self):
        assert DoclingParser._looks_like_memory_pressure(MemoryError()) is True
        assert DoclingParser._looks_like_memory_pressure(RuntimeError("Cannot allocate memory")) is True
        assert DoclingParser._looks_like_memory_pressure(ValueError("not a valid pdf")) is False


class TestChunkerKeepsPages:
    """The chunker carries the page range, and narrows it when it splits."""

    @pytest.fixture
    def chunker(self):
        return TextChunker(chunk_size=50, overlap_size=10, min_chunk_size=5)

    def test_single_section_chunk_keeps_its_pages(self):
        chunker = TextChunker()
        sections = [
            PaperSection(
                title="Who Qualifies",
                content=" ".join(["word"] * 200),
                page_start=7,
                page_end=8,
                blocks=[SectionBlock(word_count=200, page_start=7, page_end=8)],
            ).model_dump()
        ]

        chunks = chunker.chunk_paper(
            title="Pub 596", abstract="Abstract.", full_text="x", arxiv_id="p596", paper_id="1", sections=sections
        )

        assert chunks
        assert all(c.metadata.page_start == 7 and c.metadata.page_end == 8 for c in chunks)
        assert all(c.metadata.section_title for c in chunks)

    def test_split_section_narrows_pages_per_piece(self, chunker):
        """Each piece gets the pages of the blocks that make it up."""
        blocks = [(50, 10, 10), (50, 11, 11), (50, 12, 12)]

        early = chunker._resolve_page_range(blocks, 0, 50, (10, 12))
        middle = chunker._resolve_page_range(blocks, 50, 100, (10, 12))
        late = chunker._resolve_page_range(blocks, 100, 150, (10, 12))
        straddling = chunker._resolve_page_range(blocks, 40, 60, (10, 12))

        assert early == (10, 10)
        assert middle == (11, 11)
        assert late == (12, 12)
        assert straddling == (10, 11)

    def test_unrefinable_piece_falls_back_to_the_section_range(self, chunker):
        assert chunker._resolve_page_range([], 0, 100, (4, 9)) == (4, 9)
        assert chunker._resolve_page_range([(10, 2, 2)], 500, 600, (4, 9)) == (4, 9)

    def test_large_section_split_keeps_section_and_pages(self):
        chunker = TextChunker(chunk_size=100, overlap_size=20, min_chunk_size=10)
        words = " ".join(["alpha"] * 1200)
        sections = [
            PaperSection(
                title="Figuring the Credit",
                content=words,
                page_start=19,
                page_end=22,
                blocks=[
                    SectionBlock(word_count=400, page_start=19, page_end=19),
                    SectionBlock(word_count=400, page_start=20, page_end=21),
                    SectionBlock(word_count=400, page_start=22, page_end=22),
                ],
            ).model_dump()
        ]

        chunks = chunker.chunk_paper(
            title="Pub 596", abstract="Abstract.", full_text=words, arxiv_id="p596", paper_id="1", sections=sections
        )

        assert len(chunks) > 1
        # section_title must never be dropped when the section has one
        assert all("Figuring the Credit" in (c.metadata.section_title or "") for c in chunks)
        assert all(c.metadata.page_start is not None for c in chunks)
        # pages stay inside the section's own range, and are not all identical
        assert all(19 <= c.metadata.page_start <= 22 for c in chunks)
        assert len({c.metadata.page_start for c in chunks}) > 1

    def test_sections_read_back_as_dicts_keep_pages(self):
        """Sections come back from the database as plain dicts."""
        chunker = TextChunker()
        sections = [
            {
                "title": "Rules",
                "content": " ".join(["word"] * 300),
                "page_start": 2,
                "page_end": 3,
                "blocks": [{"word_count": 300, "page_start": 2, "page_end": 3}],
            }
        ]

        chunks = chunker.chunk_paper(
            title="T", abstract="A.", full_text="x", arxiv_id="d1", paper_id="1", sections=sections
        )

        assert chunks
        assert chunks[0].metadata.page_start == 2
        assert chunks[0].metadata.page_end == 3

    def test_short_text_chunk_no_longer_crashes(self):
        """This path raised TypeError before: _reconstruct_text takes one arg."""
        chunker = TextChunker(min_chunk_size=100)

        chunks = chunker.chunk_text("only a few words here", "d1", "1", section_title="Intro", page_range=(5, 5))

        assert len(chunks) == 1
        assert chunks[0].metadata.section_title == "Intro"
        assert chunks[0].metadata.page_start == 5

    def test_metadata_defaults_to_no_pages(self):
        meta = ChunkMetadata(
            chunk_index=0, start_char=0, end_char=1, word_count=1, overlap_with_previous=0, overlap_with_next=0
        )

        assert meta.page_start is None
        assert meta.page_end is None


class TestCitationModel:
    """A citation has to be able to say where it came from."""

    def base_hit(self, **over):
        hit = {
            "arxiv_id": "p596",
            "title": "Publication 596",
            "section_title": "Who Qualifies",
            "page_start": 7,
            "page_end": 8,
            "chunk_text": "You must meet the rules.",
            "pdf_url": "https://example.test/p596.pdf",
            "score": 1.23,
        }
        hit.update(over)
        return hit

    def test_full_hit_becomes_a_citation(self):
        c = Citation.from_hit(self.base_hit())

        assert c.arxiv_id == "p596"
        assert c.title == "Publication 596"
        assert c.section == "Who Qualifies"
        assert (c.page_start, c.page_end) == (7, 8)
        assert c.snippet == "You must meet the rules."
        assert c.pdf_url == "https://example.test/p596.pdf"
        assert c.score == pytest.approx(1.23)

    def test_hit_without_page_start_is_rejected(self):
        with pytest.raises(ValidationError):
            Citation.from_hit(self.base_hit(page_start=None, page_end=None))

    def test_page_end_defaults_to_page_start(self):
        c = Citation.from_hit(self.base_hit(page_start=4, page_end=None))

        assert (c.page_start, c.page_end) == (4, 4)

    def test_page_end_before_page_start_is_rejected(self):
        with pytest.raises(ValidationError):
            Citation.from_hit(self.base_hit(page_start=9, page_end=3))

    def test_page_zero_is_rejected(self):
        """Pages are 1-based."""
        with pytest.raises(ValidationError):
            Citation.from_hit(self.base_hit(page_start=0, page_end=0))

    def test_missing_section_is_empty_not_null(self):
        c = Citation.from_hit(self.base_hit(section_title=None))

        assert c.section == ""

    def test_section_read_from_either_field_name(self):
        assert read_section({"section_title": "A"}) == "A"
        assert read_section({"section_name": "B"}) == "B"
        assert read_section({"section": "C"}) == "C"
        assert read_section({}) == ""

    def test_snippet_is_truncated(self):
        c = Citation.from_hit(self.base_hit(chunk_text="palabra " * 400))

        assert len(c.snippet) <= 501
        assert c.snippet.endswith("…")

    def test_truncate_keeps_short_text_intact(self):
        assert truncate_snippet("corto") == "corto"


class TestCitationsFromHits:
    def test_one_citation_per_chunk_not_per_document(self):
        hits = [
            {"arxiv_id": "p596", "title": "Pub 596", "section_title": "A", "page_start": 7, "page_end": 7, "score": 1.0},
            {"arxiv_id": "p596", "title": "Pub 596", "section_title": "B", "page_start": 19, "page_end": 19, "score": 0.9},
        ]

        citations = citations_from_hits(hits)

        assert len(citations) == 2
        assert [c.section for c in citations] == ["A", "B"]

    def test_chunks_without_pages_are_skipped(self):
        """Chunks indexed before page provenance need their document re-ingested."""
        hits = [
            {"arxiv_id": "old", "title": "Old", "score": 1.0},
            {"arxiv_id": "new", "title": "New", "page_start": 3, "page_end": 3, "score": 0.9},
        ]

        citations = citations_from_hits(hits)

        assert len(citations) == 1
        assert citations[0].arxiv_id == "new"

    def test_empty_input(self):
        assert citations_from_hits([]) == []
        assert citations_from_hits(None) == []

    def test_round_trip_through_graph_state(self):
        hits = [{"arxiv_id": "d", "title": "T", "page_start": 2, "page_end": 3, "score": 0.5}]
        original = citations_from_hits(hits)

        restored = citations_from_dicts([c.model_dump() for c in original])

        assert restored == original

    def test_malformed_state_entries_are_dropped(self):
        assert citations_from_dicts([{"arxiv_id": "x"}]) == []


class TestEnsurePageMapping:
    """put_mapping must be idempotent on an index that already exists."""

    def client_with(self, properties):
        client = OpenSearchClient.__new__(OpenSearchClient)
        client.index_name = "arxiv-papers-chunks"
        client.client = MagicMock()
        client.client.indices.exists.return_value = True
        client.client.indices.get_mapping.return_value = {
            "arxiv-papers-chunks": {"mappings": {"properties": properties}}
        }
        return client

    def test_adds_both_fields_when_absent(self):
        client = self.client_with({"chunk_text": {"type": "text"}})

        assert client._ensure_page_mapping() is True
        body = client.client.indices.put_mapping.call_args.kwargs["body"]
        assert body == {"properties": {"page_start": {"type": "integer"}, "page_end": {"type": "integer"}}}

    def test_does_nothing_when_already_present(self):
        client = self.client_with({"page_start": {"type": "integer"}, "page_end": {"type": "integer"}})

        assert client._ensure_page_mapping() is False
        client.client.indices.put_mapping.assert_not_called()

    def test_adds_only_the_missing_field(self):
        client = self.client_with({"page_start": {"type": "integer"}})

        assert client._ensure_page_mapping() is True
        body = client.client.indices.put_mapping.call_args.kwargs["body"]
        assert body == {"properties": {"page_end": {"type": "integer"}}}

    def test_no_index_yet_is_a_no_op(self):
        client = self.client_with({})
        client.client.indices.exists.return_value = False

        assert client._ensure_page_mapping() is False
        client.client.indices.put_mapping.assert_not_called()

    def test_adds_source_when_absent_and_skips_when_present(self):
        missing = self.client_with({"chunk_text": {"type": "text"}})
        assert missing._ensure_source_mapping() is True
        body = missing.client.indices.put_mapping.call_args.kwargs["body"]
        assert body == {"properties": {"source": {"type": "keyword"}}}

        present = self.client_with({"source": {"type": "keyword"}})
        assert present._ensure_source_mapping() is False
        present.client.indices.put_mapping.assert_not_called()


class TestSectionsSurvivePersistence:
    """The persist step between parser and chunker must not drop page fields.

    Both ingest paths used to rebuild section dicts with only title/content,
    so pages reached Postgres as nothing and the chunker had none to read.
    """

    def persisted_section(self):
        return PaperSection(
            title="Who Qualifies",
            content="You must meet the rules.",
            page_start=7,
            page_end=8,
            blocks=[SectionBlock(word_count=5, page_start=7, page_end=8)],
        )

    def test_model_dump_keeps_page_fields(self):
        dumped = self.persisted_section().model_dump()

        assert dumped["page_start"] == 7
        assert dumped["page_end"] == 8
        assert dumped["blocks"][0]["page_start"] == 7

    def test_local_ingest_serializes_full_sections(self):
        """tools/ingest_local.py must not hand-pick section fields."""
        source = (pathlib.Path(__file__).parents[3] / "tools" / "ingest_local.py").read_text()

        assert '"sections": [s.model_dump() for s in pdf_content.sections]' in source
        assert '{"title": s.title, "content": s.content}' not in source

    def test_arxiv_ingest_serializes_full_sections(self):
        """src/services/metadata_fetcher.py must not hand-pick section fields."""
        source = (pathlib.Path(__file__).parents[3] / "src" / "services" / "metadata_fetcher.py").read_text()

        assert "sections = [section.model_dump() for section in pdf_content.sections]" in source
        assert '{"title": section.title, "content": section.content}' not in source

    def test_round_trip_parser_to_chunker_keeps_pages(self):
        """The full hop: parsed section -> persisted dict -> chunk with pages."""
        section = PaperSection(
            title="Figuring the Credit",
            content=" ".join(["word"] * 300),
            page_start=19,
            page_end=20,
            blocks=[SectionBlock(word_count=300, page_start=19, page_end=20)],
        )
        persisted = json.dumps([section.model_dump()])  # exactly what the DB stores

        chunks = TextChunker().chunk_paper(
            title="Pub 596", abstract="Abstract.", full_text="x", arxiv_id="irs:p596", paper_id="1", sections=persisted
        )

        assert chunks
        assert chunks[0].metadata.page_start == 19
        assert chunks[0].metadata.page_end == 20


class TestSnippetShowsThePassage:
    """The chunker's document header must not eat the snippet.

    Chunks are indexed as "<title>\\n\\nAbstract: <abstract>\\n\\nSection: …" so the
    passage carries context into the embedding. Returned verbatim, that header
    was 50% of every snippet and identical across all citations.
    """

    TITLE = "Schedule F (Form 1040), Profit or Loss From Farming"
    ABSTRACT = "For the latest information, go to the IRS site."
    BODY = "Real estate and personal property taxes on farm business assets are deductible."

    def chunk_text(self, section="Line 29", joiner="\n\n"):
        return f"{self.TITLE}\n\nAbstract: {self.ABSTRACT}\n\nSection: {section}{joiner}{self.BODY}"

    def test_header_is_removed(self):
        out = strip_chunk_header(self.chunk_text(), title=self.TITLE, abstract=self.ABSTRACT)

        assert out == self.BODY
        assert "Abstract:" not in out

    def test_citation_snippet_starts_at_the_passage(self):
        c = Citation.from_hit(
            {
                "arxiv_id": "irs:i1040sf-2025",
                "title": self.TITLE,
                "abstract": self.ABSTRACT,
                "section_title": "Line 29",
                "page_start": 8,
                "page_end": 8,
                "chunk_text": self.chunk_text(),
                "score": 1.0,
            }
        )

        assert c.snippet == self.BODY
        assert self.TITLE not in c.snippet

    def test_split_section_keeps_its_body_intact(self):
        """Word-based splitting collapses the newlines; do not cut blindly."""
        collapsed = self.chunk_text(section="Lines 32a Through 32f", joiner=" ")

        out = strip_chunk_header(collapsed, title=self.TITLE, abstract=self.ABSTRACT)

        # header gone, but the body survives even though the marker ran together
        assert self.ABSTRACT not in out
        assert self.BODY in out

    def test_text_without_a_header_is_untouched(self):
        assert strip_chunk_header(self.BODY, title=self.TITLE, abstract=self.ABSTRACT) == self.BODY

    def test_missing_title_or_abstract_is_safe(self):
        text = self.chunk_text()

        assert strip_chunk_header(text, title="", abstract="") == text.strip()

    def test_more_of_the_passage_now_fits(self):
        long_body = "palabra " * 200
        text = f"{self.TITLE}\n\nAbstract: {self.ABSTRACT}\n\nSection: X\n\n{long_body}"

        stripped = truncate_snippet(strip_chunk_header(text, self.TITLE, self.ABSTRACT))
        verbatim = truncate_snippet(text)

        assert stripped.startswith("palabra")
        assert verbatim.startswith(self.TITLE)


class TestSplitSectionHeading:
    """A split section collapses its newlines, so match the heading literally."""

    TITLE = "Schedule F (Form 1040), Profit or Loss From Farming"
    ABSTRACT = "For the latest information, go to the IRS site."
    BODY = "Include all ordinary and necessary farm expenses not deducted elsewhere."

    def collapsed(self, heading="Lines 32a Through 32f"):
        """What word-based chunking leaves: no newlines around the heading."""
        return f"{self.TITLE}\n\nAbstract: {self.ABSTRACT}\n\nSection: {heading} {self.BODY}"

    @pytest.mark.parametrize(
        "stored,expected",
        [
            ("Lines 32a Through 32f (Part 1)", "Lines 32a Through 32f"),
            ("References (Part 4) + Combined", "References"),
            ("Limitations + Combined", "Limitations"),
            ("Line 29 (Part 12)", "Line 29"),
            # a genuinely combined heading is not bookkeeping: leave it alone
            ("CCS Concepts + Keywords", "CCS Concepts + Keywords"),
            ("What's New", "What's New"),
            ("", ""),
        ],
    )
    def test_base_name(self, stored, expected):
        assert section_base_name(stored) == expected

    def test_heading_is_removed_from_a_split_chunk(self):
        out = strip_chunk_header(
            self.collapsed(),
            title=self.TITLE,
            abstract=self.ABSTRACT,
            section="Lines 32a Through 32f (Part 1)",
        )

        assert out == self.BODY
        assert not out.startswith("Section:")

    def test_heading_is_kept_when_it_does_not_match(self):
        """Never cut on a guess: a mismatch leaves the text as it was."""
        out = strip_chunk_header(
            self.collapsed(),
            title=self.TITLE,
            abstract=self.ABSTRACT,
            section="Some Other Heading",
        )

        assert out.startswith("Section: Lines 32a Through 32f")
        assert self.BODY in out

    def test_without_a_section_the_body_is_preserved(self):
        out = strip_chunk_header(self.collapsed(), title=self.TITLE, abstract=self.ABSTRACT, section="")

        assert self.BODY in out

    def test_citation_snippet_starts_at_the_passage(self):
        c = Citation.from_hit(
            {
                "arxiv_id": "irs:i1040sf-2025",
                "title": self.TITLE,
                "abstract": self.ABSTRACT,
                "section_title": "Lines 32a Through 32f (Part 1)",
                "page_start": 8,
                "page_end": 9,
                "chunk_text": self.collapsed(),
                "score": 1.0,
            }
        )

        assert c.snippet == self.BODY
        # the section field keeps "(Part 1)": that part is informative
        assert c.section == "Lines 32a Through 32f (Part 1)"
