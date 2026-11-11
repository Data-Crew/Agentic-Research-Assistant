from datetime import datetime
from typing import List, Optional
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from src.models.paper import Paper
from src.schemas.arxiv.paper import PaperCreate


class PaperRepository:
    def __init__(self, session: Session):
        self.session = session

    def create(self, paper: PaperCreate) -> Paper:
        data = paper.model_dump()
        if not data.get("domains"):
            data["domains"] = []
        db_paper = Paper(**data)
        self.session.add(db_paper)
        self.session.commit()
        self.session.refresh(db_paper)
        return db_paper

    def get_by_arxiv_id(self, arxiv_id: str) -> Optional[Paper]:
        stmt = select(Paper).where(Paper.arxiv_id == arxiv_id)
        return self.session.scalar(stmt)

    def get_local_papers_missing_content_hash(self) -> List[Paper]:
        """Local-source papers whose content hash was never recorded."""
        stmt = select(Paper).where(
            Paper.source == "local",
            or_(Paper.content_hash.is_(None), Paper.content_hash == ""),
        )
        return list(self.session.scalars(stmt))

    def get_by_content_hash(self, content_hash: str, exclude_arxiv_id: Optional[str] = None) -> Optional[Paper]:
        """Paper already storing this content hash, optionally excluding one arxiv_id."""
        stmt = select(Paper).where(Paper.content_hash == content_hash)
        if exclude_arxiv_id is not None:
            stmt = stmt.where(Paper.arxiv_id != exclude_arxiv_id)
        return self.session.scalar(stmt)

    def get_by_id(self, paper_id: UUID) -> Optional[Paper]:
        stmt = select(Paper).where(Paper.id == paper_id)
        return self.session.scalar(stmt)

    def get_all(self, limit: int = 100, offset: int = 0) -> List[Paper]:
        stmt = select(Paper).order_by(Paper.published_date.desc()).limit(limit).offset(offset)
        return list(self.session.scalars(stmt))

    def get_count(self) -> int:
        stmt = select(func.count(Paper.id))
        return self.session.scalar(stmt) or 0

    def get_processed_papers(self, limit: int = 100, offset: int = 0) -> List[Paper]:
        """Get papers that have been successfully processed with PDF content."""
        stmt = (
            select(Paper)
            .where(Paper.pdf_processed == True)
            .order_by(Paper.pdf_processing_date.desc())
            .limit(limit)
            .offset(offset)
        )
        return list(self.session.scalars(stmt))

    def get_unprocessed_papers(self, limit: int = 100, offset: int = 0) -> List[Paper]:
        """Get papers that haven't been processed for PDF content yet."""
        stmt = select(Paper).where(Paper.pdf_processed == False).order_by(Paper.published_date.desc()).limit(limit).offset(offset)
        return list(self.session.scalars(stmt))

    def get_papers_with_raw_text(self, limit: int = 100, offset: int = 0) -> List[Paper]:
        """Get papers that have raw text content stored."""
        stmt = select(Paper).where(Paper.raw_text != None).order_by(Paper.pdf_processing_date.desc()).limit(limit).offset(offset)
        return list(self.session.scalars(stmt))

    def get_processing_stats(self) -> dict:
        """Get statistics about PDF processing status."""
        total_papers = self.get_count()

        # Count processed papers
        processed_stmt = select(func.count(Paper.id)).where(Paper.pdf_processed == True)
        processed_papers = self.session.scalar(processed_stmt) or 0

        # Count papers with text
        text_stmt = select(func.count(Paper.id)).where(Paper.raw_text != None)
        papers_with_text = self.session.scalar(text_stmt) or 0

        return {
            "total_papers": total_papers,
            "processed_papers": processed_papers,
            "papers_with_text": papers_with_text,
            "processing_rate": (processed_papers / total_papers * 100) if total_papers > 0 else 0,
            "text_extraction_rate": (papers_with_text / processed_papers * 100) if processed_papers > 0 else 0,
        }

    def update(self, paper: Paper) -> Paper:
        self.session.add(paper)
        self.session.commit()
        self.session.refresh(paper)
        return paper

    def delete(self, paper: Paper) -> None:
        self.session.delete(paper)
        self.session.commit()

    @staticmethod
    def _merge_domains(existing: list | None, incoming: list | None) -> list[str]:
        """Union domain tags, preserving order of first appearance."""
        merged: list[str] = []
        for tag in list(existing or []) + list(incoming or []):
            if tag and tag not in merged:
                merged.append(tag)
        return merged

    def upsert(self, paper_create: PaperCreate) -> Paper:
        # Check if paper already exists
        existing_paper = self.get_by_arxiv_id(paper_create.arxiv_id)
        if existing_paper:
            # Update existing paper with new content
            payload = paper_create.model_dump(exclude_unset=True)
            incoming_domains = payload.pop("domains", None)
            for key, value in payload.items():
                setattr(existing_paper, key, value)
            if incoming_domains is not None:
                existing_paper.domains = self._merge_domains(existing_paper.domains, incoming_domains)
            return self.update(existing_paper)
        else:
            # Create new paper (default empty domains list when unset)
            data = paper_create.model_dump(exclude_unset=True)
            if not data.get("domains"):
                data["domains"] = []
            db_paper = Paper(**data)
            self.session.add(db_paper)
            self.session.commit()
            self.session.refresh(db_paper)
            return db_paper
