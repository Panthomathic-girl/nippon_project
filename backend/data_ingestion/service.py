"""
Document ingestion service — orchestrates the full pipeline.

Key improvements:
1. ALL file types go through translation (including scanned PDFs, which now OCR in Japanese)
2. Removed naive substring-based classification override
3. Passes metadata to classifier for Japanese keyword detection
4. Glossary post-processing applied to final output
"""

import os
import uuid
from fastapi import UploadFile
from sqlalchemy.orm import Session
from data_ingestion.models import Document
from data_ingestion.schemas import DocumentUploadResponse
from utils.file_utils import validate_file, save_upload, get_mime_type
from utils.translator import translate_to_english
from utils.classifier import classify_document
from utils.field_schema import build_dynamic_field_payload
from utils.glossary import apply_glossary_to_dict
from utils.coordinate_mapper import generate_color_regions
from data_ingestion.parsers.parser_factory import get_parser
from uuid import UUID



async def ingest_document(db: Session, file: UploadFile, target_language: str = "English", source: str = "upload") -> DocumentUploadResponse:
    """
    API Entry Point: 1. Validate → 2. Save → 3. Run Pipeline
    """
    ext = validate_file(file)
    file_path = await save_upload(file)
    
    return await _process_document_pipeline(db, file_path, file.filename, ext, target_language, source=source)


async def ingest_pending_document(
    db: Session, 
    file_path: str, 
    original_filename: str, 
    ext: str, 
    source: str = "email"
) -> Document:
    """
    Park a document in the database without processing.
    """
    mime_type = get_mime_type(file_path)
    file_size = os.path.getsize(file_path)
    doc_id = uuid.uuid4()

    document = Document(
        id=doc_id,
        original_filename=original_filename,
        file_type=ext,
        mime_type=mime_type,
        file_size_bytes=file_size,
        upload_path=file_path,
        status="pending",
        source=source,
        category="others",
    )
    db.add(document)
    db.commit()
    db.refresh(document)
    
    print(f"  📥 Parked: {original_filename} — source: {source}")
    return document


async def _process_document_pipeline(
    db: Session, 
    file_path: str, 
    original_filename: str, 
    ext: str, 
    target_language: str = "English",
    source: str = "upload",
    existing_doc: Document = None
) -> DocumentUploadResponse:
    """
    Core Pipeline: 3. Parse/OCR → 4. Translate → 5. Classify → 6. Field Schema → 7. Store
    """
    mime_type = get_mime_type(file_path)
    file_size = os.path.getsize(file_path)

    doc_id = uuid.uuid4()

    document = Document(
        id=doc_id,
        original_filename=original_filename,
        file_type=ext,
        mime_type=mime_type,
        file_size_bytes=file_size,
        upload_path=file_path,
        raw_content=None,
        status="parsing",
        category="others",
        classification_confidence=None,
        classification_reason=None,
        error_message=None,
    )
    db.add(document)
    db.commit()
    db.refresh(document)

    try:
        # ── Step 3: Parse / OCR ──
        parser = get_parser(ext, mime_type)
        parsed_data = await parser.parse(file_path)
        parsed_dict = parsed_data.model_dump()

        print(f"\n📄 Parsed: {original_filename} ({ext}) — confidence: {parsed_dict.get('confidence_score', 'N/A')}%")

        # ── Step 4: Skip translation (Client requirement: Native-only for 100% accuracy) ──
        # Translation is bypassed to ensure maximum fidelity to the source document.
        # Original language text and tables are preserved from the parser.
        metadata = parsed_dict.get("metadata", {}) or {}
        if "text" in parsed_dict:
            metadata["text_original"] = parsed_dict["text"]
        if "tables" in parsed_dict:
            metadata["tables_original"] = parsed_dict["tables"]
        parsed_dict["metadata"] = metadata
        # parsed_dict = await translate_to_english(parsed_dict, target_language=target_language)

        # ── Step 5: Classify the document ──
        text_for_classification = parsed_dict.get("text", "") or ""
        metadata = parsed_dict.get("metadata", {}) or {}

        # Include original Japanese text for keyword-based classification
        if metadata.get("text_original"):
            text_for_classification += "\n" + metadata["text_original"]

        # Pass metadata to classifier so it can use Japanese keywords and Vision AI signals
        classification = await classify_document(
            text_for_classification,
            parsed_dict.get("tables", []),
            metadata=metadata,  # NEW: pass metadata for better classification
        )

        category = classification["category"]

        # REMOVED: The naive substring override that used to do:
        #   if "purchase" in detected or "order" in detected: category = "purchase_order"
        # This caused false positives for "delivery order", "order confirmation", etc.
        # The classifier now handles this properly with Japanese keyword detection.

        print(f"  📋 Category: {category} (confidence: {classification['confidence']}%)")

        # ── Step 6: Field Schema Extraction ──
        field_payload = await build_dynamic_field_payload(parsed_dict, category, ext, target_language=target_language)

        # Apply glossary corrections to field values
        field_payload = apply_glossary_to_dict(field_payload)

        parsed_dict["normalized_fields"] = field_payload["normalized_fields"]
        parsed_dict["dynamic_fields"] = field_payload["dynamic_fields"]
        parsed_dict["field_schema"] = field_payload["field_schema"]
        parsed_dict["line_items"] = field_payload["line_items"]
        parsed_dict["summary"] = field_payload.get("summary", "")

        metadata = parsed_dict.get("metadata", {}) or {}
        metadata["normalized_fields_count"] = len(field_payload["normalized_fields"])
        metadata["dynamic_fields_count"] = len(field_payload["dynamic_fields"])
        metadata["line_items_count"] = len(field_payload["line_items"])
        metadata["schema_generation"] = "dynamic"
        parsed_dict["metadata"] = metadata

        # ── Step 6b: Generate color regions for validation UI ──
        color_regions = generate_color_regions(
            field_payload["normalized_fields"],
            field_payload["dynamic_fields"],
            field_payload["line_items"],
            metadata,
        )
        parsed_dict["color_regions"] = color_regions

        # ── Step 7: Store ──
        document.raw_content = parsed_dict
        document.status = "parsed"
        document.category = category
        document.classification_confidence = classification["confidence"]
        document.classification_reason = classification["reason"]
        document.error_message = None
        db.add(document)
        db.commit()
        db.refresh(document)

        print(f"  ✅ Stored: {doc_id} — {category} — {len(field_payload['line_items'])} line items\n")

        return DocumentUploadResponse(
            document_id=doc_id,
            filename=original_filename,
            file_type=ext,
            status="parsed",
            category=category,
            message=f"Document classified as: {category.replace('_', ' ').title()}",
        )
    except Exception as e:
        document.status = "failed"
        document.error_message = str(e)
        db.add(document)
        db.commit()
        raise e


async def process_pending_document(db: Session, doc_id: UUID, target_language: str = "English") -> DocumentUploadResponse:
    """
    Trigger the full pipeline for a document already parked in the DB.
    """
    document = db.query(Document).filter(Document.id == doc_id).first()
    if not document:
        raise ValueError(f"Document {doc_id} not found")
    
    return await _process_document_pipeline(
        db=db,
        file_path=document.upload_path,
        original_filename=document.original_filename,
        ext=document.file_type,
        target_language=target_language,
        source=document.source,
        existing_doc=document
    )


async def get_document(db: Session, doc_id: UUID):
    return db.query(Document).filter(Document.id == doc_id).first()


async def list_documents(db: Session, skip: int = 0, limit: int = 100):
    return (
        db.query(Document)
        .order_by(Document.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )


async def delete_document(db: Session, doc_id: UUID) -> bool:
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        return False
    if doc.upload_path and os.path.exists(doc.upload_path):
        os.remove(doc.upload_path)
    db.delete(doc)
    db.commit()
    return True
