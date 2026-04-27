from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
import uuid


class DocumentUploadResponse(BaseModel):
    document_id: uuid.UUID
    filename: str
    file_type: str
    status: str
    category: str = "others"
    message: str


class ParsedContent(BaseModel):
    text: Optional[str] = None
    tables: Optional[List[Any]] = None
    metadata: Optional[Dict[str, Any]] = None
    page_dimensions: Optional[List[Dict[str, Any]]] = None
    source_regions: Optional[Dict[str, Any]] = None
    normalized_fields: Optional[List[Dict[str, Any]]] = None
    dynamic_fields: Optional[List[Dict[str, Any]]] = None
    field_schema: Optional[List[Dict[str, Any]]] = None
    line_items: Optional[List[Dict[str, Any]]] = None
    confidence_score: Optional[int] = None  # 1-100 percentage
    language: str = "und"
    preview_image_base64: Optional[str] = None  # NEW: For instant frontend preview


class DocumentDetailResponse(BaseModel):
    id: uuid.UUID
    original_filename: str
    file_type: str
    mime_type: Optional[str] = None
    file_size_bytes: Optional[int] = None
    raw_content: Optional[Dict[str, Any]] = None
    status: str
    source: str = "upload"
    category: str = "others"
    classification_confidence: Optional[int] = None  # 1-100 percentage
    classification_reason: Optional[str] = None
    error_message: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True
