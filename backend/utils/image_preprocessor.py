"""
Image pre-processing for improved OCR accuracy on scanned documents.
Enhances contrast, sharpens text, and normalizes images before Vision AI extraction.
"""

import io
import base64
from PIL import Image, ImageEnhance, ImageFilter, ImageOps


def preprocess_image_bytes(image_bytes: bytes, dpi: int = 300) -> bytes:
    """
    Standard balanced pre-processing for typed documents.
    """
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode != "L":
        gray = img.convert("L")
    else:
        gray = img.copy()

    # Contrast and brightness normalization
    gray = ImageEnhance.Contrast(gray).enhance(1.8)
    gray = ImageEnhance.Brightness(gray).enhance(1.1)
    
    # Sharpness enhancement
    final = gray.filter(ImageFilter.UnsharpMask(radius=2, percent=150, threshold=3))
    
    final_rgb = final.convert("RGB")
    buf = io.BytesIO()
    final_rgb.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def preprocess_for_handwritten(image_bytes: bytes) -> bytes:
    """
    Maximum enhancement for handwritten or extremely faint documents.
    """
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode != "L":
        gray = img.convert("L")
    else:
        gray = img.copy()

    # Dramatic contrast and sharpening
    gray = ImageEnhance.Contrast(gray).enhance(3.0)
    gray = ImageEnhance.Sharpness(gray).enhance(4.0)

    # Thresholding
    threshold = 140
    binarized = gray.point(lambda x: 255 if x > threshold else 0, mode="1")

    # Dilate slightly to connect broken strokes (using MaxFilter)
    dilated = binarized.filter(ImageFilter.MaxFilter(3)) # Actually erodes black on white if background is white
    # Wait, MaxFilter is Dilate for bright pixels. For black text on white background, 
    # we want MinFilter to thicken the black.
    thickened = binarized.filter(ImageFilter.MinFilter(3))

    final_rgb = thickened.convert("RGB")
    buf = io.BytesIO()
    final_rgb.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def image_bytes_to_base64(image_bytes: bytes) -> str:
    """Convert image bytes to base64 string."""
    return base64.b64encode(image_bytes).decode("utf-8")


def detect_is_handwritten(image_bytes: bytes) -> bool:
    """
    More sensitive handwriting detection.
    Handwritten docs have a higher distribution of mid-gray levels 
    due to varied pressure and slant.
    """
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode != "L":
        img = img.convert("L")

    histogram = img.histogram()
    total_pixels = sum(histogram)
    if total_pixels == 0: return False

    # Count pixels that are NOT backgrounds (typical background > 200)
    # and NOT solid black (typical black < 50)
    ink_pixels = sum(histogram[50:200])
    ink_ratio = ink_pixels / total_pixels

    # Lowered threshold to 5% — even a small amount of handwriting 
    # should trigger the enhanced pipeline
    return ink_ratio > 0.05
