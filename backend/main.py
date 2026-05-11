import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from config import settings
from data_ingestion.router import router as ingestion_router
from database.session import init_db, SessionLocal
from utils.email_utils import download_attachments_from_unread
from data_ingestion.service import upload_only
import uvicorn
import asyncio
from loguru import logger

def _sync_download_attachments():
    """Synchronous wrapper for email download — runs in a thread to avoid blocking."""
    import importlib
    from utils.email_utils import download_attachments_from_unread as _download
    import asyncio
    # Since download_attachments_from_unread is async but uses sync imaplib internally,
    # we need to call the sync parts directly. We'll create a minimal sync version here.
    from utils.email_utils import get_email_connection
    import email as email_lib
    from email.header import decode_header
    import uuid as _uuid

    mail = get_email_connection()
    if not mail:
        return []

    downloaded_files = []
    try:
        mail.select("INBOX")
        status, messages = mail.search(None, 'UNSEEN')
        if status != "OK":
            return []

        for num in messages[0].split():
            status, data = mail.fetch(num, "(RFC822)")
            if status != "OK":
                continue

            raw_email = data[0][1]
            msg = email_lib.message_from_bytes(raw_email)

            subject, encoding = decode_header(msg.get("Subject", ""))[0]
            if isinstance(subject, bytes):
                subject = subject.decode(encoding or "utf-8")

            if "[PROCESS]" not in subject.upper():
                continue

            logger.info(f"Processing automated email: {subject}")

            attachments_found_in_msg = 0
            for part in msg.walk():
                if part.get_content_maintype() == "multipart":
                    continue

                filename = part.get_filename()
                if not filename:
                    continue

                decoded_filename, enc = decode_header(filename)[0]
                if isinstance(decoded_filename, bytes):
                    decoded_filename = decoded_filename.decode(enc or "utf-8")

                filename = decoded_filename
                logger.info(f"Found file in email: {filename}")

                ext = filename.split(".")[-1].lower()
                if ext not in settings.ALLOWED_EXTENSIONS:
                    logger.warning(f"Skipping unsupported attachment: {filename} (extension: {ext})")
                    continue

                unique_filename = f"{_uuid.uuid4()}.{ext}"
                file_path = os.path.join(settings.UPLOAD_DIR, unique_filename)

                payload = part.get_payload(decode=True)
                with open(file_path, "wb") as f:
                    f.write(payload)

                downloaded_files.append((file_path, filename, ext))
                attachments_found_in_msg += 1
                logger.info(f"Successfully saved: {filename} -> {unique_filename}")

            if attachments_found_in_msg == 0:
                logger.warning(f"Email with subject '{subject}' had no valid attachments.")

            mail.store(num, '+FLAGS', '\\Seen')

        mail.logout()
        return downloaded_files

    except Exception as e:
        logger.error(f"Error while polling emails: {e}")
        try:
            mail.logout()
        except Exception:
            pass
        return []


async def poll_emails_loop():
    """Background loop to check for emails and upload documents (no auto-processing).
    
    IMPORTANT: The IMAP library (imaplib) is synchronous/blocking.
    We run it in a thread executor so it does NOT freeze the main server.
    This ensures that your Refresh button and API requests stay fast
    even while the email check is happening.
    """
    logger.info("📧 Email polling background task started.")
    logger.info(f"   Email: {settings.EMAIL_USER}")
    logger.info(f"   Host: {settings.EMAIL_HOST}")
    logger.info(f"   Poll interval: {settings.EMAIL_POLL_INTERVAL}s")
    logger.info(f"   Password configured: {'Yes' if settings.EMAIL_PASSWORD else 'NO — emails will not work!'}")
    
    while True:
        try:
            logger.info("📧 Polling for new emails...")
            
            # ── Run blocking IMAP code in a THREAD (non-blocking) ──
            loop = asyncio.get_event_loop()
            attachments = await loop.run_in_executor(None, _sync_download_attachments)
            
            if attachments:
                logger.info(f"📎 Found {len(attachments)} attachments from automated email flow.")
                
                # ── Upload each attachment (NO processing) ──
                db = SessionLocal()
                try:
                    for file_path, original_filename, ext in attachments:
                        logger.info(f"   Uploading: {original_filename} ({ext}) — source: email")
                        await upload_only(
                            db=db,
                            file_path=file_path,
                            original_filename=original_filename,
                            ext=ext,
                            upload_source="email",
                        )
                finally:
                    db.close()
            else:
                logger.info("📧 No new emails with [PROCESS] in subject found.")
            
        except Exception as e:
            logger.error(f"❌ Critical error in email polling loop: {e}")
            import traceback
            logger.error(traceback.format_exc())
        
        # Wait for the configured interval
        await asyncio.sleep(settings.EMAIL_POLL_INTERVAL)


async def cleanup_stuck_documents():
    """Background task that runs every 30 minutes.
    
    If a document has been stuck in 'processing' status for more than 30 minutes,
    it means the server crashed or restarted during AI processing.
    This task automatically marks those documents as 'failed' so the user
    sees a clear error instead of an infinite loading spinner.
    """
    while True:
        try:
            # Wait 30 minutes between cleanups
            await asyncio.sleep(1800)  # 1800 seconds = 30 minutes
            
            db = SessionLocal()
            try:
                cutoff_time = datetime.utcnow() - timedelta(minutes=30)
                result = db.execute(
                    text(
                        "UPDATE documents SET status = 'failed', "
                        "error_message = 'Processing timed out — the server may have restarted. Please re-upload and try again.' "
                        "WHERE status = 'processing' AND updated_at < :cutoff"
                    ),
                    {"cutoff": cutoff_time},
                )
                db.commit()
                
                stuck_count = result.rowcount
                if stuck_count > 0:
                    logger.warning(f"🧹 Cleanup: Marked {stuck_count} stuck document(s) as 'failed'.")
                else:
                    logger.debug("🧹 Cleanup: No stuck documents found.")
            finally:
                db.close()
                
        except Exception as e:
            logger.error(f"❌ Error in cleanup task: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup logic
    init_db()
    
    # ── File Lock: Ensure only ONE worker runs background tasks ──
    # When running with multiple workers (--production), each worker gets its
    # own copy of this lifespan. We use a file lock so only the first worker
    # to grab the lock runs email polling and cleanup. The others skip it.
    lock_file_path = os.path.join(settings.UPLOAD_DIR, ".email_poll_lock")
    lock_acquired = False
    lock_file = None
    
    try:
        import fcntl
        lock_file = open(lock_file_path, "w")
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        lock_acquired = True
        logger.info("🔒 This worker acquired the background task lock — email polling & cleanup will run here.")
    except (IOError, OSError):
        logger.info("⏭️  Another worker is handling background tasks — this worker will only serve API requests.")
    
    tasks = []
    if lock_acquired:
        tasks.append(asyncio.create_task(poll_emails_loop()))
        tasks.append(asyncio.create_task(cleanup_stuck_documents()))
    
    yield
    
    # Shutdown logic
    for task in tasks:
        task.cancel()
    if lock_file:
        try:
            import fcntl
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            lock_file.close()
            os.remove(lock_file_path)
        except Exception:
            pass

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan,
    redirect_slashes=False,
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
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--production", action="store_true", help="Run with multiple workers for production")
    args = parser.parse_args()
    
    if args.production:
        # Production mode: 4 workers, no reload
        logger.info("🚀 Starting in PRODUCTION mode with 4 workers...")
        uvicorn.run(
            "main:app",
            host="0.0.0.0",
            port=8000,
            workers=4,
        )
    else:
        # Development mode: 1 worker, auto-reload
        uvicorn.run(
            "main:app", 
            host="0.0.0.0", 
            port=8000, 
            reload=True,
            reload_excludes=["uploads/*", "**/__pycache__/*", "*.pyc"]
        )
