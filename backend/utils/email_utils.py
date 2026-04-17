import imaplib
import email
import os
import uuid
import re
from email.header import decode_header
from config import settings
from loguru import logger

def get_email_connection():
    """Establish IMAP connection to Gmail."""
    try:
        if not settings.EMAIL_USER or not settings.EMAIL_PASSWORD:
            logger.warning("⚠️ EMAIL_USER or EMAIL_PASSWORD not configured in .env")
            return None
        logger.info(f"📧 Connecting to {settings.EMAIL_HOST} as {settings.EMAIL_USER}...")
        mail = imaplib.IMAP4_SSL(settings.EMAIL_HOST)
        mail.login(settings.EMAIL_USER, settings.EMAIL_PASSWORD)
        logger.info("✅ Email connection successful")
        return mail
    except imaplib.IMAP4.error as e:
        logger.error(f"❌ IMAP authentication failed: {e}")
        logger.error("   → For Gmail: Enable 2FA and create an App Password at https://myaccount.google.com/apppasswords")
        return None
    except Exception as e:
        logger.error(f"❌ Failed to connect to email inbox: {e}")
        return None

async def download_attachments_from_unread():
    """
    Search for unread emails with [PROCESS] in the subject,
    download supported attachments, and return a list of (file_path, original_filename).
    """
    mail = get_email_connection()
    if not mail:
        return []

    downloaded_files = []
    try:
        mail.select("INBOX")
        # Search for UNSEEN (unread) emails
        status, messages = mail.search(None, 'UNSEEN')
        if status != "OK":
            return []

        for num in messages[0].split():
            # Fetch the email message by ID
            status, data = mail.fetch(num, "(RFC822)")
            if status != "OK":
                continue

            raw_email = data[0][1]
            msg = email.message_from_bytes(raw_email)

            # ── Step 1: Decode Subject ──
            subject, encoding = decode_header(msg.get("Subject", ""))[0]
            if isinstance(subject, bytes):
                subject = subject.decode(encoding or "utf-8")
            
            # ── Step 2: Filter by Subject ──
            # Only process if subject contains [PROCESS]
            if "[PROCESS]" not in subject.upper():
                continue

            logger.info(f"Processing automated email: {subject}")

            # ── Step 3: Iterate through parts to find attachments ──
            attachments_found_in_msg = 0
            for part in msg.walk():
                if part.get_content_maintype() == "multipart":
                    continue
                
                # Some attachments don't have Content-Disposition but do have a filename
                filename = part.get_filename()
                if not filename:
                    continue

                decoded_filename, encoding = decode_header(filename)[0]
                if isinstance(decoded_filename, bytes):
                    decoded_filename = decoded_filename.decode(encoding or "utf-8")
                
                filename = decoded_filename
                logger.info(f"Found file in email: {filename}")

                # ── Step 4: Validate Extension ──
                ext = filename.split(".")[-1].lower()
                if ext not in settings.ALLOWED_EXTENSIONS:
                    logger.warning(f"Skipping unsupported attachment: {filename} (extension: {ext})")
                    continue

                # ── Step 5: Save Attachment ──
                unique_filename = f"{uuid.uuid4()}.{ext}"
                file_path = os.path.join(settings.UPLOAD_DIR, unique_filename)
                
                payload = part.get_payload(decode=True)
                with open(file_path, "wb") as f:
                    f.write(payload)
                
                downloaded_files.append((file_path, filename, ext))
                attachments_found_in_msg += 1
                logger.info(f"Successfully saved: {filename} -> {unique_filename}")

            if attachments_found_in_msg == 0:
                logger.warning(f"Email with subject '{subject}' had no valid attachments.")

            # ── Step 6: Mark as SEEN (Read) ──
            # (IMAP fetch RFC822 usually marks as read automatically, but we ensure it here)
            mail.store(num, '+FLAGS', '\\Seen')

        mail.logout()
        return downloaded_files

    except Exception as e:
        logger.error(f"Error while polling emails: {e}")
        if mail:
            mail.logout()
        return []
