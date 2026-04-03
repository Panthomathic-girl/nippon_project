import os
import uuid
import aiofiles
from fastapi import UploadFile, HTTPException, status
from config import settings
import magic


def validate_file(file: UploadFile):
    """Validate file extension."""
    ext = file.filename.split(".")[-1].lower()
    if ext not in settings.ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File extension '.{ext}' is not supported. Allowed: {settings.ALLOWED_EXTENSIONS}",
        )
    return ext


async def save_upload(file: UploadFile) -> str:
    """Save UploadFile to local disk with a unique name."""
    ext = file.filename.split(".")[-1].lower()
    unique_filename = f"{uuid.uuid4()}.{ext}"
    file_path = os.path.join(settings.UPLOAD_DIR, unique_filename)

    async with aiofiles.open(file_path, "wb") as out_file:
        while content := await file.read(1024 * 1024):
            await out_file.write(content)

    return file_path


def get_mime_type(file_path: str) -> str:
    """Detect MIME type from file content."""
    try:
        return magic.from_file(file_path, mime=True)
    except:
        return "application/octet-stream"
