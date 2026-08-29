"""Source reference resolver for arXiv, local, and operational documents."""

import re

ARXIV_RE = re.compile(r"^(\d{4}\.\d{4,5}|[a-z.\-]+/\d{7})(v\d+)?$", re.IGNORECASE)


def looks_like_arxiv(arxiv_id: str) -> bool:
    """Return True for classic arXiv ids with optional version suffix."""
    return bool(arxiv_id and ARXIV_RE.match(arxiv_id))


def resolve_pdf_source(arxiv_id: str, pdf_url: str = "", title: str = "") -> str:
    """Return a real source reference: stored pdf_url, arxiv.org PDF URL, or title+id."""
    if pdf_url:
        return pdf_url
    if looks_like_arxiv(arxiv_id):
        arxiv_id_clean = arxiv_id.split("v")[0] if "v" in arxiv_id else arxiv_id
        return f"https://arxiv.org/pdf/{arxiv_id_clean}.pdf"
    if title:
        return f"{title} ({arxiv_id})"
    return arxiv_id or ""
