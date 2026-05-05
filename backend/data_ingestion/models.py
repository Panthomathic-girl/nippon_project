from sqlalchemy import Column, String, DateTime, JSON, BigInteger, Text, func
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
    status = Column(String(50), default="uploaded")  # uploaded, parsing, parsed, failed
    upload_source = Column(String(20), default="manual")  # "manual" or "email"
    category = Column(String(50), default="others")
    classification_confidence = Column(BigInteger)
    classification_reason = Column(Text)
    error_message = Column(Text)
    created_at = Column(DateTime, default=func.now())
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())

    def __repr__(self):
        return f"<Document(id={self.id}, name={self.original_filename})>"
