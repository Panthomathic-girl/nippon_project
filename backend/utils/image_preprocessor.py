"""
Image pre-processing for improved OCR accuracy on scanned documents.
Enhances contrast, sharpens text, and normalizes images before Vision AI extraction.
"""

import io
import base64
from PIL import Image, ImageEnhance, ImageFilter, ImageOps


def preprocess_image_bytes(image_bytes: bytes, dpi: int = 300) -> bytes:
    """
    Unified high-fidelity pre-processing.
    Optimized for sharp printed text while maintaining enough contrast for legible handwriting.
    """
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode != "L":
        gray = img.convert("L")
    else:
        gray = img.copy()

    # Contrast enhancement (balanced for OCR logic)
    # We use a moderate 1.5x boost to avoid burning out faint strokes
    gray = ImageEnhance.Contrast(gray).enhance(1.5)
    
    # Advanced Sharpening (Unsharp Mask)
    # This keeps characters crisp for mapping without the 'bloating' of a MinFilter
    final = gray.filter(ImageFilter.UnsharpMask(radius=1.5, percent=180, threshold=2))
    
    final_rgb = final.convert("RGB")
    buf = io.BytesIO()
    final_rgb.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def preprocess_for_handwritten(image_bytes: bytes) -> bytes:
    """
    Fallback for manual override or known low-quality scans.
    Uses unified pipeline as the new baseline to avoid destructive binarization.
    """
    return preprocess_image_bytes(image_bytes)


def image_bytes_to_base64(image_bytes: bytes) -> str:
    """Convert image bytes to base64 string."""
    return base64.b64encode(image_bytes).decode("utf-8")


def detect_is_handwritten(image_bytes: bytes) -> bool:
    """
    [DISCONTINUED] Neutralized pixel-ratio heuristic.
    Returning False to favor the high-fidelity unified pipeline.
    If handwriting is present, Vision AI handles it natively in the main OCR call.
    """
    return False
