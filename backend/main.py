import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from config import settings
from data_ingestion.router import router as ingestion_router
from database.session import init_db, SessionLocal
from utils.email_utils import download_attachments_from_unread
from data_ingestion.service import _process_document_pipeline
import uvicorn
import asyncio
from loguru import logger

async def poll_emails_loop():
    """Background loop to check for emails and process documents."""
    logger.info("📧 Email polling background task started.")
    logger.info(f"   Email: {settings.EMAIL_USER}")
    logger.info(f"   Host: {settings.EMAIL_HOST}")
    logger.info(f"   Poll interval: {settings.EMAIL_POLL_INTERVAL}s")
    logger.info(f"   Password configured: {'Yes' if settings.EMAIL_PASSWORD else 'NO — emails will not work!'}")
    
    while True:
        try:
            logger.info("📧 Polling for new emails...")
            # ── 1. Download Attachments ──
            attachments = await download_attachments_from_unread()
            
            if attachments:
                logger.info(f"📎 Found {len(attachments)} attachments from automated email flow.")
                
                # ── 2. Process each attachment ──
                db = SessionLocal()
                try:
                    for file_path, original_filename, ext in attachments:
                        logger.info(f"   Processing: {original_filename} ({ext})")
                        from data_ingestion.service import ingest_pending_document
                        await ingest_pending_document(
                            db=db,
                            file_path=file_path,
                            original_filename=original_filename,
                            ext=ext,
                            source="email"
                        )
                finally:
                    db.close()
            else:
                logger.info("📧 No new emails with [PROCESS] in subject found.")
            
        except Exception as e:
            logger.error(f"❌ Critical error in email polling loop: {e}")
            import traceback
            logger.error(traceback.format_exc())
        
        # Wait for the configured interval (default 300 seconds)
        await asyncio.sleep(settings.EMAIL_POLL_INTERVAL)

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup logic
    init_db()
    
    # Start the email polling background task
    polling_task = asyncio.create_task(poll_emails_loop())
    
    yield
    # Shutdown logic
    polling_task.cancel()

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(ingestion_router, prefix=settings.API_V1_STR)


# Lifespan handled startup above


@app.get("/")
async def root():
    return {
        "message": f"Welcome to {settings.PROJECT_NAME}",
        "docs": "/docs",
        "status": "online",
    }


if __name__ == "__main__":
    uvicorn.run(
        "main:app", 
        host="0.0.0.0", 
        port=8000, 
        reload=True,
        reload_excludes=["uploads/*", "**/__pycache__/*", "*.pyc"]
    )
