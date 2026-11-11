"""Document origin: arXiv pipeline vs a file uploaded by hand.

``papers.arxiv_id`` stays the unique document id for both. ``source`` says
which door the file came through, so a local PDF is not treated as an arXiv
download when rebuilding page citations.
"""

from typing import Any, Optional

SOURCE_ARXIV = "arxiv"
SOURCE_LOCAL = "local"
VALID_SOURCES = frozenset({SOURCE_ARXIV, SOURCE_LOCAL})


def infer_source_from_pdf_url(pdf_url: Optional[str]) -> str:
    """Classify a stored PDF URL when ``source`` was never written.

    An arXiv host means the DAG (or an arXiv client) fetched it. Anything else,
    including ``file://`` and a missing URL, is a manual upload.
    """
    if pdf_url and "arxiv.org" in pdf_url.lower():
        return SOURCE_ARXIV
    return SOURCE_LOCAL


def resolved_source(current: Optional[str], pdf_url: Optional[str]) -> str:
    """Keep an explicit source. Infer only when the column is still empty."""
    if current in VALID_SOURCES:
        return current
    return infer_source_from_pdf_url(pdf_url)


def sections_have_page(sections: Any) -> bool:
    """True when parsed sections already carry a page number.

    Re-indexing the stored text cannot invent a page. A paper whose sections
    already have ``page_start`` does not need another PDF parse.
    """
    if not isinstance(sections, list):
        return False
    for section in sections:
        if isinstance(section, dict):
            if section.get("page_start"):
                return True
            for block in section.get("blocks") or []:
                if isinstance(block, dict) and block.get("page_start"):
                    return True
        elif getattr(section, "page_start", None):
            return True
    return False


def plan_backfill(
    *,
    source: Optional[str],
    pdf_url: Optional[str],
    domains: Optional[list],
    sections: Any,
    requested_domains: list[str],
    chunks_have_page: Optional[bool] = None,
) -> str:
    """Decide what a page backfill should do with one paper.

    Pages in Postgres are not enough to skip: the backfill writes the parsed
    sections to Postgres before indexing, so a failed index leaves Postgres
    with pages and OpenSearch without them. ``chunks_have_page`` is what the
    index shows: True when at least one chunk has ``page_start``, False when
    none has, None when it was not (or could not be) read. Only False turns a
    paged paper back into ``reparse``; "at least one" keeps a paper whose
    parser found pages for only some sections from being re-embedded on
    every run without gaining a page.

    :returns: ``reparse``, ``skip_local``, ``skip_has_pages``, or ``skip_domain``
    """
    tags = set(domains or [])
    if not tags.intersection(requested_domains):
        return "skip_domain"
    origin = resolved_source(source, pdf_url)
    if origin != SOURCE_ARXIV:
        return "skip_local"
    if sections_have_page(sections) and chunks_have_page is not False:
        return "skip_has_pages"
    return "reparse"
