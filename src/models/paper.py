import uuid
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, Column, DateTime, String, Text
from sqlalchemy.dialects.postgresql import UUID
from src.db.interfaces.postgresql import Base


class Paper(Base):
    __tablename__ = "papers"

    # Core arXiv metadata
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    arxiv_id = Column(String, unique=True, nullable=False, index=True)
    title = Column(String, nullable=False)
    authors = Column(JSON, nullable=False)
    abstract = Column(Text, nullable=False)
    categories = Column(JSON, nullable=False)
    # Corpus niche tags (playbook ids), e.g. ["synthetic-population", "cs-ai"]
    domains = Column(JSON, nullable=False, default=list)
    published_date = Column(DateTime, nullable=False)
    pdf_url = Column(String, nullable=False)
    # "arxiv" when the DAG fetched the PDF; "local" when it was uploaded by hand.
    source = Column(String, nullable=True)

    # Local-file ingestion state (family directory DAG): sha256 of the file
    # content and its path relative to the ingest root (<profile>/<domain>/<file>).
    content_hash = Column(String, nullable=True)
    source_path = Column(String, nullable=True)

    # Parsed PDF content (added for comprehensive storage)
    raw_text = Column(Text, nullable=True)
    sections = Column(JSON, nullable=True)
    references = Column(JSON, nullable=True)

    # PDF processing metadata
    parser_used = Column(String, nullable=True)
    parser_metadata = Column(JSON, nullable=True)
    pdf_processed = Column(Boolean, default=False, nullable=False)
    pdf_processing_date = Column(DateTime, nullable=True)

    # Timestamps
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))
