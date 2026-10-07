import logging
from pathlib import Path
from typing import Optional

import pypdfium2 as pdfium
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from src.exceptions import PDFParsingException, PDFValidationError
from src.schemas.pdf_parser.models import (
    PaperFigure,
    PaperSection,
    PaperTable,
    ParserType,
    PdfContent,
    SectionBlock,
)

logger = logging.getLogger(__name__)

#: Pages per window when a whole-document convert runs out of memory.
PAGE_WINDOW = 25

#: Docling labels that start a new section instead of adding body text.
HEADING_LABELS = ("title", "section_header")


class DoclingParser:
    """Docling PDF parser for scientific document processing."""

    def __init__(
        self,
        max_pages: int,
        max_file_size_mb: int,
        do_ocr: bool = False,
        do_table_structure: bool = True,
        page_window: int = PAGE_WINDOW,
    ):
        """Initialize DocumentConverter with optimized pipeline options.

        :param max_pages: Maximum number of pages to process
        :param max_file_size_mb: Maximum file size in MB
        :param do_ocr: Enable OCR for scanned PDFs (default: False, very slow)
        :param do_table_structure: Extract table structures (default: True)
        :param page_window: Pages per window when a whole-document convert runs out of memory
        """
        # Configure pipeline options
        pipeline_options = PdfPipelineOptions(
            do_table_structure=do_table_structure,
            do_ocr=do_ocr,  # Usually disabled for speed
        )

        self._converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)})
        self._warmed_up = False
        self.max_pages = max_pages
        self.max_file_size_bytes = max_file_size_mb * 1024 * 1024
        self.page_window = page_window

    def _warm_up_models(self):
        """Pre-warm the models with a small dummy document to avoid cold start."""
        if not self._warmed_up:
            # This happens only once per DoclingParser instance
            self._warmed_up = True

    def _validate_pdf(self, pdf_path: Path) -> bool:
        """Comprehensive PDF validation including size and page limits.

        :param pdf_path: Path to PDF file
        :returns: True if PDF appears valid and within limits, False otherwise
        """
        try:
            # Check file exists and is not empty
            if pdf_path.stat().st_size == 0:
                logger.error(f"PDF file is empty: {pdf_path}")
                raise PDFValidationError(f"PDF file is empty: {pdf_path}")

            # Check file size limit
            file_size = pdf_path.stat().st_size
            if file_size > self.max_file_size_bytes:
                logger.warning(
                    f"PDF file size ({file_size / 1024 / 1024:.1f}MB) exceeds limit ({self.max_file_size_bytes / 1024 / 1024:.1f}MB), skipping processing"
                )
                raise PDFValidationError(
                    f"PDF file too large: {file_size / 1024 / 1024:.1f}MB > {self.max_file_size_bytes / 1024 / 1024:.1f}MB"
                )

            # Check if file starts with PDF header
            with open(pdf_path, "rb") as f:
                header = f.read(8)
                if not header.startswith(b"%PDF-"):
                    logger.error(f"File does not have PDF header: {pdf_path}")
                    raise PDFValidationError(f"File does not have PDF header: {pdf_path}")

            # Check page count limit
            pdf_doc = pdfium.PdfDocument(str(pdf_path))
            actual_pages = len(pdf_doc)
            pdf_doc.close()

            if actual_pages > self.max_pages:
                logger.warning(
                    f"PDF has {actual_pages} pages, exceeding limit of {self.max_pages} pages. Skipping processing to avoid performance issues."
                )
                raise PDFValidationError(f"PDF has too many pages: {actual_pages} > {self.max_pages}")

            return True

        except PDFValidationError:
            raise
        except Exception as e:
            logger.error(f"Error validating PDF {pdf_path}: {e}")
            raise PDFValidationError(f"Error validating PDF {pdf_path}: {e}")

    @staticmethod
    def _page_span(element) -> tuple[Optional[int], Optional[int]]:
        """Read the page provenance Docling attaches to a text element.

        In this Docling version every item in ``element.prov`` is a
        ProvenanceItem carrying a 1-based ``page_no``. An element can span more
        than one page, so the span is the min/max across its provenance.
        Windowed converts report absolute page numbers, so no offset is needed.

        :param element: A Docling text element
        :returns: ``(page_start, page_end)``, or ``(None, None)`` with no provenance
        """
        prov = getattr(element, "prov", None) or []
        pages = [p.page_no for p in prov if getattr(p, "page_no", None) is not None]
        if not pages:
            return None, None
        return min(pages), max(pages)

    @classmethod
    def _sections_from_document(cls, doc, sections: Optional[list] = None) -> list:
        """Build sections with page ranges from a converted Docling document.

        :param doc: Docling document
        :param sections: Existing sections to append to (for windowed converts)
        :returns: List of PaperSection, each with its page range and block spans
        """
        out = sections if sections is not None else []
        title = "Content"
        parts: list[str] = []
        blocks: list[SectionBlock] = []
        # Carried forward so a block without provenance still lands on a page.
        last_page = None

        def flush():
            nonlocal title, parts, blocks
            content = "\n".join(parts).strip()
            if content:
                pages = [b.page_start for b in blocks] + [b.page_end for b in blocks]
                out.append(
                    PaperSection(
                        title=title,
                        content=content,
                        page_start=min(pages) if pages else None,
                        page_end=max(pages) if pages else None,
                        blocks=list(blocks),
                    )
                )
            parts = []
            blocks = []

        for element in getattr(doc, "texts", []) or []:
            label = getattr(element, "label", None)
            label = getattr(label, "value", label)
            text = (getattr(element, "text", "") or "").strip()
            start, end = cls._page_span(element)
            if start is not None:
                last_page = end

            if label in HEADING_LABELS:
                flush()
                title = text or "Content"
                continue

            if not text:
                continue

            parts.append(text)
            page_start = start if start is not None else last_page
            page_end = end if end is not None else last_page
            if page_start is not None and page_end is not None:
                blocks.append(
                    SectionBlock(
                        word_count=len(text.split()),
                        page_start=page_start,
                        page_end=page_end,
                    )
                )

        flush()
        return out

    @staticmethod
    def _looks_like_memory_pressure(exc: Exception) -> bool:
        """True when an exception reads like the converter ran out of memory."""
        if isinstance(exc, MemoryError):
            return True
        msg = str(exc).lower()
        return "memory" in msg or "out of ram" in msg or "cannot allocate" in msg

    def _page_count(self, pdf_path: Path) -> int:
        """Page count of the PDF, used to lay out windows."""
        pdf_doc = pdfium.PdfDocument(str(pdf_path))
        try:
            return len(pdf_doc)
        finally:
            pdf_doc.close()

    def _extract_content(self, pdf_path: Path) -> tuple[list, str, bool]:
        """Convert the PDF and extract sections, windowing only if forced to.

        :param pdf_path: Path to the PDF
        :returns: ``(sections, raw_text, windowed)``
        """
        try:
            result = self._converter.convert(
                str(pdf_path),
                max_num_pages=self.max_pages,
                max_file_size=self.max_file_size_bytes,
            )
            doc = result.document
            return self._sections_from_document(doc), doc.export_to_text(), False
        except Exception as e:
            if not self._looks_like_memory_pressure(e):
                raise
            logger.warning(
                "Whole-document convert ran out of memory for %s; retrying in %s-page windows",
                pdf_path.name,
                self.page_window,
            )

        total = min(self._page_count(pdf_path), self.max_pages)
        sections: list = []
        texts: list[str] = []

        for first in range(1, total + 1, self.page_window):
            last = min(first + self.page_window - 1, total)
            logger.info("Converting %s pages %s-%s", pdf_path.name, first, last)
            result = self._converter.convert(
                str(pdf_path),
                max_file_size=self.max_file_size_bytes,
                page_range=(first, last),
            )
            doc = result.document
            # Pages come from provenance, which stays absolute across windows.
            self._sections_from_document(doc, sections)
            texts.append(doc.export_to_text())

        return sections, "\n".join(texts), True

    def parse_pdf(self, pdf_path: Path) -> Optional[PdfContent]:
        """Parse PDF using Docling parser.
        Limited to 20 pages to avoid memory issues with large papers.

        :param pdf_path: Path to PDF file
        :returns: PdfContent object or None if parsing failed
        """
        try:
            # Validate PDF first (includes size and page limits)
            self._validate_pdf(pdf_path)

            # Warm up models on first use
            self._warm_up_models()

            # One convert for the whole document; fall back to page windows only
            # if that runs out of memory. Windows stay one logical document.
            sections, raw_text, windowed = self._extract_content(pdf_path)

            # Focus on what arXiv API doesn't provide: structured full text content only
            return PdfContent(
                sections=sections,
                figures=[],  # Removed: basic metadata not useful
                tables=[],  # Removed: basic metadata not useful
                raw_text=raw_text,
                references=[],
                parser_used=ParserType.DOCLING,
                metadata={
                    "source": "docling",
                    "note": "Content extracted from PDF, metadata comes from arXiv API",
                    "windowed": windowed,
                },
            )

        except PDFValidationError as e:
            # Handle size/page limit validation errors gracefully by returning None
            error_msg = str(e).lower()
            if "too large" in error_msg or "too many pages" in error_msg:
                logger.info(f"Skipping PDF processing due to size/page limits: {e}")
                return None
            else:
                # Re-raise other validation errors (corrupted files, etc.)
                raise
        except Exception as e:
            logger.error(f"Failed to parse PDF with Docling: {e}")
            logger.error(f"PDF path: {pdf_path}")
            logger.error(f"PDF size: {pdf_path.stat().st_size} bytes")
            logger.error(f"Error type: {type(e).__name__}")

            # Add specific handling for common issues
            error_msg = str(e).lower()

            # Note: Page and size limit checks are now handled in _validate_pdf method

            if "not valid" in error_msg:
                logger.error("PDF appears to be corrupted or not a valid PDF file")
                raise PDFParsingException(f"PDF appears to be corrupted or invalid: {pdf_path}")
            elif "timeout" in error_msg:
                logger.error("PDF processing timed out - file may be too complex")
                raise PDFParsingException(f"PDF processing timed out: {pdf_path}")
            elif "memory" in error_msg or "ram" in error_msg:
                logger.error("Out of memory - PDF may be too large or complex")
                raise PDFParsingException(f"Out of memory processing PDF: {pdf_path}")
            elif "max_num_pages" in error_msg or "page" in error_msg:
                logger.error(f"PDF processing issue likely related to page limits (current limit: {self.max_pages} pages)")
                raise PDFParsingException(
                    f"PDF processing failed, possibly due to page limit ({self.max_pages} pages). Error: {e}"
                )
            else:
                raise PDFParsingException(f"Failed to parse PDF with Docling: {e}")
