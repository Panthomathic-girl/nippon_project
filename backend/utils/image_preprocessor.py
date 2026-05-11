"""
Image pre-processing for improved OCR accuracy on scanned documents.
Enhances contrast, sharpens text, and normalizes images before Vision AI extraction.

Key improvement: Smart detection — clean digital images are sent RAW (no filters)
to prevent degradation of already-perfect text.
"""

import io
import base64
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps, ImageStat


def is_clean_digital_image(image_bytes: bytes, white_threshold: float = 0.65, edge_density_threshold: float = 0.12) -> bool:
    """
    Detect whether an image is a clean, born-digital document (like a digital invoice/PDF export)
    vs a noisy scan or photograph.

    A clean digital image has:
    - High percentage of near-white pixels (clean background)
    - Sharp, well-defined edges (no blur or noise grain)
    - Low color variance in the background regions

    Returns True if the image is clean and should NOT be pre-processed.
    """
    try:
        img = Image.open(io.BytesIO(image_bytes))

        # Work on a reduced-size version for speed
        thumb = img.copy()
        thumb.thumbnail((800, 800))
        gray = thumb.convert("L")

        pixels = list(gray.getdata())
        total = len(pixels)
        if total == 0:
            return False

        # 1. White pixel ratio — clean digital docs have lots of white background
        near_white_count = sum(1 for p in pixels if p >= 230)
        white_ratio = near_white_count / total

        # 2. Noise detection — check standard deviation of "background" pixels
        # In a clean image, the background is uniform (low std dev)
        background_pixels = [p for p in pixels if p >= 200]
        if len(background_pixels) > 100:
            bg_array = np.array(background_pixels, dtype=np.float32)
            bg_std = float(np.std(bg_array))
        else:
            bg_std = 50.0  # High noise assumed if few background pixels

        # 3. Color image detection — if it has vivid colors, it's digital
        if img.mode in ("RGB", "RGBA"):
            stat = ImageStat.Stat(thumb.convert("RGB"))
            # Check if the color channels have meaningful variance (not grayscale)
            r_std, g_std, b_std = stat.stddev[:3]
            has_color = max(abs(r_std - g_std), abs(g_std - b_std), abs(r_std - b_std)) > 5
        else:
            has_color = False

        is_clean = (
            white_ratio >= white_threshold  # Mostly white background
            and bg_std < 8.0                # Very uniform background
        )

        # Colored digital documents (like Image 1 with blue headers) are always clean
        if has_color and white_ratio >= 0.45 and bg_std < 12.0:
            is_clean = True

        return is_clean

    except Exception:
        return False


def preprocess_image_bytes(image_bytes: bytes, dpi: int = 300) -> bytes:
    """
    Smart pre-processing pipeline:
    - If the image is a clean digital document, return it AS-IS (in full color).
    - If the image is a noisy scan, apply contrast/sharpening to improve OCR.
    """
    if is_clean_digital_image(image_bytes):
        print("    🟢 Clean digital image detected — skipping filters, sending original")
        # Return the original image unchanged (preserve color, sharpness)
        # Just ensure it's in RGB PNG format for consistency
        img = Image.open(io.BytesIO(image_bytes))
        if img.mode == "RGBA":
            # Flatten alpha to white background
            background = Image.new("RGB", img.size, (255, 255, 255))
            background.paste(img, mask=img.split()[3])
            img = background
        elif img.mode != "RGB":
            img = img.convert("RGB")

        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()

    # --- Noisy/scanned image: apply enhancement filters ---
    print("    🔧 Noisy/scanned image detected — applying enhancement filters")
    img = Image.open(io.BytesIO(image_bytes))

    # Step 1: Convert to RGB first to preserve any color information
    if img.mode == "RGBA":
        background = Image.new("RGB", img.size, (255, 255, 255))
        background.paste(img, mask=img.split()[3])
        img = background
    elif img.mode != "RGB":
        img = img.convert("RGB")

    # Step 2: Slight brightness boost for dark scans
    brightness = ImageStat.Stat(img.convert("L")).mean[0]
    if brightness < 120:
        img = ImageEnhance.Brightness(img).enhance(1.3)

    # Step 3: Denoise with median filter (removes speckle noise without blurring text)
    img = img.filter(ImageFilter.MedianFilter(size=3))

    # Step 4: Higher contrast for handwritten docs (makes strokes stand out)
    img = ImageEnhance.Contrast(img).enhance(1.8)

    # Step 5: Stronger Unsharp Mask for stroke clarity
    # Higher percent + lower threshold = sharper character edges for k/ℓ/g/8
    img = img.filter(ImageFilter.UnsharpMask(radius=2.0, percent=250, threshold=1))

    # Step 6: Aggressive color reduction to make text strokes stand out
    img = ImageEnhance.Color(img).enhance(0.3)

    # Step 7: Stroke enhancement — autocontrast makes faint pencil strokes much darker
    gray = img.convert("L")
    gray = ImageOps.autocontrast(gray, cutoff=1)
    img = gray.convert("RGB")

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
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
