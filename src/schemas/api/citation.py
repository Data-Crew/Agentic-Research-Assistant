"""Per-chunk citations shared by hybrid search and the RAG endpoints.

A citation points at one retrieved passage: which document, which section, which
pages, and the text that was actually read. One entry per chunk used -- never
one per document, so two passages from the same paper cite separately.
"""

import logging
import re
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

logger = logging.getLogger(__name__)

#: Longest snippet kept on a citation before truncation.
SNIPPET_MAX_CHARS = 500


def read_section(hit: Dict[str, Any]) -> str:
    """Read a chunk's section name from a search hit.

    The indexer writes ``section_title``; some older call sites and fixtures
    used ``section_name``. Both are accepted here so the section cannot be lost
    to a naming mismatch, and the API exposes it as ``section``.

    :param hit: Chunk document from OpenSearch
    :returns: Section name, or empty string when the chunk has no heading
    """
    return (hit.get("section_title") or hit.get("section_name") or hit.get("section") or "").strip()


#: Bookkeeping the chunker appends to a section title: "(Part 2)", "+ Combined".
_SECTION_SUFFIX_RE = re.compile(r"\s*\(Part \d+\)\s*$|\s*\+ Combined\s*$")


def section_base_name(section: str) -> str:
    """Return the heading as it is printed inside the chunk text.

    The chunker records "Lines 32a Through 32f (Part 1)" or
    "References (Part 4) + Combined" on the chunk, but writes the plain heading
    into the text. Peeling the suffixes gives the exact string to match on.

    :param section: Section title as stored on the chunk
    :returns: The heading without the chunker's suffixes
    """
    name = (section or "").strip()
    previous = None
    while name and name != previous:
        previous = name
        name = _SECTION_SUFFIX_RE.sub("", name).strip()
    return name


def strip_chunk_header(text: str, title: str = "", abstract: str = "", section: str = "") -> str:
    """Drop the document header the chunker prepends to every chunk.

    Each chunk is indexed as ``<title>\n\nAbstract: <abstract>\n\nSection: …``
    so that the passage carries document context into the embedding. That is
    right for retrieval and wrong for a citation snippet: the title is already
    a field, the abstract is identical on every citation, and together they ate
    half of the snippet before the passage even started.

    Only exact prefixes are removed, so nothing is guessed. A split section has
    its newlines collapsed by word-based chunking; there the heading is matched
    literally against ``section`` instead, and left alone if it does not match.

    :param text: Raw chunk text
    :param title: Document title stored on the chunk
    :param abstract: Document abstract stored on the chunk
    :param section: Section title stored on the chunk, used to match the heading
    :returns: The passage, without the repeated document header
    """
    body = text or ""

    if title and abstract:
        header = f"{title}\n\nAbstract: {abstract}\n\n"
        if body.startswith(header):
            body = body[len(header) :]

    if body.startswith("Section: "):
        boundary = body.find("\n\n")
        if 0 < boundary <= 200:
            # Whole-section chunk: the blank line still marks where the body starts
            body = body[boundary + 2 :]
        else:
            # Split section: newlines are gone, so match the heading literally
            base = section_base_name(section)
            prefix = f"Section: {base}"
            if base and body.startswith(prefix):
                body = body[len(prefix) :]

    return body.strip()


def truncate_snippet(text: str, limit: int = SNIPPET_MAX_CHARS) -> str:
    """Shorten chunk text for display, on a word boundary when possible."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip()
    return f"{cut or text[:limit]}…"


class Citation(BaseModel):
    """One retrieved passage, addressable enough to look up by hand.

    ``page_start`` is required: a citation that cannot say which page it came
    from is not a citation. Chunks indexed before page provenance existed have
    no page, so they are skipped by :func:`citations_from_hits` until their
    document is re-ingested.
    """

    arxiv_id: str = Field(description="Document id this repo already uses for the source")
    title: str = Field(default="", description="Document title")
    section: str = Field(default="", description="Section heading; empty when the chunk has none")
    page_start: int = Field(description="First page of the passage (1-based)", ge=1)
    page_end: int = Field(description="Last page of the passage (1-based); may equal page_start", ge=1)
    snippet: str = Field(default="", description="Text of the chunk, truncated")
    pdf_url: str = Field(default="", description="Link to the source PDF")
    score: float = Field(default=0.0, description="Retrieval score of this chunk")

    @field_validator("snippet")
    @classmethod
    def cap_snippet(cls, v: str) -> str:
        return truncate_snippet(v)

    @model_validator(mode="after")
    def pages_in_order(self) -> "Citation":
        if self.page_end < self.page_start:
            raise ValueError(f"page_end ({self.page_end}) is before page_start ({self.page_start})")
        return self

    @classmethod
    def from_hit(cls, hit: Dict[str, Any]) -> "Citation":
        """Build a citation from a chunk search hit.

        :param hit: Chunk document from OpenSearch, plus ``score``
        :returns: Citation for that chunk
        :raises ValidationError: If the chunk carries no usable page range
        """
        page_start = hit.get("page_start")
        page_end = hit.get("page_end")
        if page_end is None:
            page_end = page_start

        return cls(
            arxiv_id=hit.get("arxiv_id") or "",
            title=hit.get("title") or "",
            section=read_section(hit),
            page_start=page_start,
            page_end=page_end,
            snippet=strip_chunk_header(
                hit.get("chunk_text") or hit.get("snippet") or "",
                title=hit.get("title") or "",
                abstract=hit.get("abstract") or "",
                section=read_section(hit),
            ),
            pdf_url=hit.get("pdf_url") or "",
            score=float(hit.get("score") or 0.0),
        )


def citations_from_hits(hits: List[Dict[str, Any]]) -> List[Citation]:
    """Build one citation per chunk, with no de-duplication by document.

    Chunks without a page range are skipped and logged: they were indexed
    before page provenance existed and need their document re-ingested.

    :param hits: Chunk documents from OpenSearch, in rank order
    :returns: Citations in the same order, one per usable chunk
    """
    citations: List[Citation] = []
    missing: List[str] = []

    for hit in hits or []:
        try:
            citations.append(Citation.from_hit(hit))
        except Exception as e:
            arxiv_id = hit.get("arxiv_id") or "unknown"
            missing.append(arxiv_id)
            logger.debug("Skipping citation for chunk of %s: %s", arxiv_id, e)

    if missing:
        logger.warning(
            "No page provenance on %s chunk(s) from %s; re-ingest those documents to cite a page",
            len(missing),
            ", ".join(sorted(set(missing))),
        )

    return citations


def citations_from_documents(documents: List[Any]) -> List[Citation]:
    """Build citations from LangChain Documents produced by agentic retrieval.

    :param documents: Documents whose metadata carries the chunk fields
    :returns: One citation per document that has a page range
    """
    hits: List[Dict[str, Any]] = []
    for doc in documents or []:
        meta: Dict[str, Any] = dict(getattr(doc, "metadata", None) or {})
        meta.setdefault("chunk_text", getattr(doc, "page_content", "") or "")
        hits.append(meta)
    return citations_from_hits(hits)


def citation_dicts(citations: List[Citation]) -> List[Dict[str, Any]]:
    """Serialize citations for carrying through graph state."""
    return [c.model_dump() for c in citations]


def citations_from_dicts(raw: Optional[List[Dict[str, Any]]]) -> List[Citation]:
    """Rebuild citations that were carried through graph state as dicts."""
    out: List[Citation] = []
    for item in raw or []:
        try:
            out.append(Citation(**item))
        except Exception as e:
            logger.debug("Dropping malformed citation %s: %s", item, e)
    return out
