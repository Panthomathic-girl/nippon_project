from sqlalchemy import Column, String, DateTime, JSON, BigInteger, Text, func, event, Index
from sqlalchemy.orm import deferred
from sqlalchemy.dialects.postgresql import UUID
import uuid
from database.session import Base


class Document(Base):
    __tablename__ = "documents"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    original_filename = Column(String(500), nullable=False)
    file_type = Column(String(50), nullable=False)  # pdf, xlsx, docx, etc.
    mime_type = Column(String(100))
    file_size_bytes = Column(BigInteger)
    upload_path = Column(String(1000))  # local/S3 path
    raw_content = Column(JSON)  # parsed text, tables, metadata (using JSON/JSONB)
    status = Column(String(50), default="uploaded", index=True)  # uploaded, parsing, parsed, failed
    # upload_source is deferred so it won't appear in the default SELECT.
    # This prevents crashes when the column hasn't been added to the DB yet.
    upload_source = deferred(Column(String(20), default="manual"))  # "manual" or "email"
    category = Column(String(50), default="others")
    classification_confidence = Column(BigInteger)
    classification_reason = Column(Text)
    error_message = Column(Text)
    created_at = Column(DateTime, default=func.now(), index=True)  # Indexed for fast sorting
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

    # Composite index for the stuck-document cleanup query (status + updated_at)
    __table_args__ = (
        Index("ix_documents_status_updated", "status", "updated_at"),
    )

    @property
    def safe_upload_source(self):
        """Access upload_source safely, returning 'manual' if the column doesn't exist in DB."""
        try:
            return self.upload_source or "manual"
        except Exception:
            return "manual"

    def __repr__(self):
        return f"<Document(id={self.id}, name={self.original_filename})>"

