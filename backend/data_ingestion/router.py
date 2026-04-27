from fastapi import APIRouter, UploadFile, File, Form, HTTPException, status, Depends, Query
from fastapi.responses import FileResponse
from fastapi.responses import Response
from sqlalchemy.orm import Session
# 
from data_ingestion.schemas import DocumentUploadResponse, DocumentDetailResponse
from data_ingestion.service import ingest_document, get_document, list_documents, delete_document
from database.session import get_db
from uuid import UUID

router = APIRouter(prefix="/documents", tags=["Data Ingestion"])


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    target_language: str = Form(default="English"),
    db: Session = Depends(get_db),
):
    """Upload and parse a document (PDF, Excel, Word, XML, CSV, Image).
    
    target_language: The language to translate the document into.
                     Defaults to 'English' if not specified.
    """
    try:
        return await ingest_document(db, file, target_language=target_language)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.post("/{document_id}/process", response_model=DocumentUploadResponse)
async def process_doc(
    document_id: UUID,
    target_language: str = Query(default="English"),
    db: Session = Depends(get_db),
):
    """Manually trigger the AI processing pipeline for a pending document."""
    try:
        from data_ingestion.service import process_pending_document
        return await process_pending_document(db, document_id, target_language=target_language)
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))


@router.get("/{document_id}", response_model=DocumentDetailResponse)
async def read_document(document_id: UUID, db: Session = Depends(get_db)):
    """Retrieve full details and parsed content of a document by ID."""
    doc = await get_document(db, document_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return doc


@router.get("/{document_id}/file")
async def read_document_file(document_id: UUID, db: Session = Depends(get_db)):
    """Stream the original uploaded file for viewer previews."""
    doc = await get_document(db, document_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    import os
    if not doc.upload_path or not os.path.exists(doc.upload_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Original file not found on disk")
    return FileResponse(
        path=doc.upload_path,
        media_type=doc.mime_type or "application/octet-stream",
        filename=doc.original_filename,
    )


@router.get("/{document_id}/preview")
async def read_document_preview(
    document_id: UUID,
    page: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
):
    """Render a preview image for the original uploaded document."""
    doc = await get_document(db, document_id)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    import os
    if not doc.upload_path or not os.path.exists(doc.upload_path):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Original file not found on disk")

    # PDF rendering disabled due to system policy restrictions (no pure Python renderer available)
    if doc.file_type.lower() == "pdf":
        return FileResponse(
            path=doc.upload_path,
            media_type="application/pdf",
            filename=doc.original_filename,
        )

    return FileResponse(
        path=doc.upload_path,
        media_type=doc.mime_type or "application/octet-stream",
        filename=doc.original_filename,
    )


@router.get("/")
async def list_docs(skip: int = 0, limit: int = 100, db: Session = Depends(get_db)):
    """List all uploaded and parsed documents."""
    return await list_documents(db, skip=skip, limit=limit)


@router.delete("/{document_id}")
async def remove_document(document_id: UUID, db: Session = Depends(get_db)):
    """Delete a document and its parsed metadata."""
    success = await delete_document(db, document_id)
    if not success:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return {"message": "Document deleted successfully"}
