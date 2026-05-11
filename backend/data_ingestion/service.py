"""
Document ingestion service — orchestrates the full pipeline.

Key improvements:
1. ALL file types go through translation (including scanned PDFs, which now OCR in Japanese)
2. Removed naive substring-based classification override
3. Passes metadata to classifier for Japanese keyword detection
4. Glossary post-processing applied to final output
5. Email attachments are upload-only (no auto-processing)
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
from utils.ocr_postprocessor import postprocess_extraction
from data_ingestion.parsers.parser_factory import get_parser
from uuid import UUID



async def ingest_document(db: Session, file: UploadFile, target_language: str = "English") -> DocumentUploadResponse:
    """
    API Entry Point (manual upload): 1. Validate → 2. Save → 3. Run Pipeline
    """
    ext = validate_file(file)
    file_path = await save_upload(file)
    
    return await _process_document_pipeline(db, file_path, file.filename, ext, target_language, upload_source="manual")


async def upload_only(
    db: Session,
    file_path: str,
    original_filename: str,
    ext: str,
    upload_source: str = "email",
) -> DocumentUploadResponse:
    """
    Upload-only: Save file to DB with status='uploaded'. No OCR/classification/extraction.
    Used for email attachments — user must manually press 'Process' later.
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
        status="uploaded",
        upload_source=upload_source,
        category="others",
        classification_confidence=None,
        classification_reason=None,
        error_message=None,
    )
    db.add(document)
    db.commit()
    db.refresh(document)

    print(f"  📥 Uploaded (no processing): {original_filename} — source: {upload_source}")

    return DocumentUploadResponse(
        document_id=doc_id,
        filename=original_filename,
        file_type=ext,
        status="uploaded",
        category="others",
        upload_source=upload_source,
        message=f"Document uploaded via {upload_source}. Ready for processing.",
    )


async def process_document(db: Session, doc_id: UUID, target_language: str = "English") -> DocumentUploadResponse:
    """
    Process an already-uploaded document (triggered by 'Process' button).
    Looks up the existing DB record and runs the full pipeline on it.
    """
    document = db.query(Document).filter(Document.id == doc_id).first()
    if not document:
        raise ValueError(f"Document {doc_id} not found")

    if document.status == "parsed":
        return DocumentUploadResponse(
            document_id=document.id,
            filename=document.original_filename,
            file_type=document.file_type,
            status="parsed",
            category=document.category,
            upload_source=getattr(document, 'upload_source', 'manual') or "manual",
            message="Document already processed.",
        )

    return await _process_document_pipeline(
        db=db,
        file_path=document.upload_path,
        original_filename=document.original_filename,
        ext=document.file_type,
        target_language=target_language,
        upload_source=getattr(document, 'upload_source', 'manual') or "manual",
        existing_document=document,
    )


async def _process_document_pipeline(
    db: Session, 
    file_path: str, 
    original_filename: str, 
    ext: str, 
    target_language: str = "English",
    upload_source: str = "manual",
    existing_document: Document = None,
) -> DocumentUploadResponse:
    """
    Core Pipeline: 3. Parse/OCR → 4. Translate → 5. Classify → 6. Field Schema → 7. Store
    """
    mime_type = get_mime_type(file_path)
    file_size = os.path.getsize(file_path)

    if existing_document:
        # Re-use existing document record (e.g., from email upload or re-process)
        document = existing_document
        doc_id = document.id
        document.status = "parsing"
        db.add(document)
        db.commit()
    else:
        # Create a new document record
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
            upload_source=upload_source,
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

        # Apply post-processing validation (unit consistency, anti-hallucination)
        field_payload = postprocess_extraction(field_payload)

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
            upload_source=getattr(document, 'upload_source', upload_source) or upload_source,
            message=f"Document classified as: {category.replace('_', ' ').title()}",
        )
    except Exception as e:
        document.status = "failed"
        document.error_message = str(e)
        db.add(document)
        db.commit()
        raise e


async def get_document(db: Session, doc_id: UUID):
    from database.session import _column_exists, engine
    
    base_cols = [
        Document.id,
        Document.original_filename,
        Document.file_type,
        Document.mime_type,
        Document.file_size_bytes,
        Document.upload_path,
        Document.raw_content,
        Document.status,
        Document.category,
        Document.classification_confidence,
        Document.classification_reason,
        Document.error_message,
        Document.created_at,
        Document.updated_at,
    ]
    
    has_upload_source = False
    try:
        with engine.connect() as conn:
            has_upload_source = _column_exists(conn, "documents", "upload_source")
    except Exception:
        pass
    
    if has_upload_source:
        base_cols.insert(8, Document.upload_source)
    
    row = (
        db.query(*base_cols)
        .filter(Document.id == doc_id)
        .first()
    )
    
    if row is None:
        return None
    
    d = dict(row._mapping)
    if "upload_source" not in d or d["upload_source"] is None:
        d["upload_source"] = "manual"
    # Also include upload_path for file serving endpoints
    if "upload_path" not in d:
        d["upload_path"] = None
    return type("DocumentRow", (), d)()


async def list_documents(db: Session, skip: int = 0, limit: int = 100):
    # Explicitly select only the columns that definitely exist in the DB.
    # upload_source is deferred and may not be present yet if migration hasn't run.
    from database.session import _column_exists, engine
    
    base_cols = [
        Document.id,
        Document.original_filename,
        Document.file_type,
        Document.mime_type,
        Document.file_size_bytes,
        Document.raw_content,
        Document.status,
        Document.category,
        Document.classification_confidence,
        Document.classification_reason,
        Document.error_message,
        Document.created_at,
        Document.updated_at,
    ]
    
    # Dynamically include upload_source only if the column exists
    has_upload_source = False
    try:
        with engine.connect() as conn:
            has_upload_source = _column_exists(conn, "documents", "upload_source")
    except Exception:
        pass
    
    if has_upload_source:
        base_cols.insert(7, Document.upload_source)  # after status
    
    rows = (
        db.query(*base_cols)
        .order_by(Document.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    
    # Convert rows to dicts for Pydantic serialization
    results = []
    for row in rows:
        d = dict(row._mapping)
        # Ensure upload_source always has a value
        if "upload_source" not in d or d["upload_source"] is None:
            d["upload_source"] = "manual"
        results.append(d)
    
    return results


async def delete_document(db: Session, doc_id: UUID) -> bool:
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if not doc:
        return False
    if doc.upload_path and os.path.exists(doc.upload_path):
        os.remove(doc.upload_path)
    db.delete(doc)
    db.commit()
    return True
