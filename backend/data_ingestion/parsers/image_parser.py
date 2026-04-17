"""
Image Parser with high-accuracy OCR pipeline.

Key improvements:
1. Language-agnostic: auto-detects the document language (not hardcoded to Japanese)
2. Smart pre-processing: clean images are sent RAW, noisy images get enhanced
3. Sends full-color images to preserve visual structure (headers, table borders, etc.)
4. TWO-PASS strategy:
   - Pass 1: Extract text + structure (fields, line items)
   - Pass 2: Extract word-level bounding boxes for color-coded mapping
5. No artificial confidence boosting
6. Uses response_mime_type for reliable JSON output
"""

import io
from PIL import Image
from google import genai
from groq import Groq
from config import settings
from data_ingestion.schemas import ParsedContent
from data_ingestion.parsers.base import BaseParser
from utils.json_extractor import extract_json_from_response
from utils.image_preprocessor import (
    preprocess_image_bytes,
    preprocess_for_handwritten,
    image_bytes_to_base64,
    detect_is_handwritten,
    is_clean_digital_image,
)


class ImageParser(BaseParser):
    def __init__(self):
        if settings.GOOGLE_API_KEY:
            self.client = genai.Client(api_key=settings.GOOGLE_API_KEY)
        else:
            self.client = None

        if settings.GROQ_API_KEY:
            self.groq_client = Groq(api_key=settings.GROQ_API_KEY)
        else:
            self.groq_client = None

    async def parse(self, file_path: str) -> ParsedContent:
        if not self.client:
            return ParsedContent(text="GOOGLE_API_KEY or GEMINI_VISION_MODEL is missing.", language="und", confidence_score=0)

        try:
            with open(file_path, "rb") as f:
                raw_bytes = f.read()

            ext = file_path.split(".")[-1].lower()
            mime_map = {
                "jpg": "image/jpeg",
                "jpeg": "image/jpeg",
                "png": "image/png",
                "tiff": "image/tiff",
            }
            mime = mime_map.get(ext, "image/jpeg")

            # Smart pre-processing: clean images pass through untouched
            processed_bytes = preprocess_image_bytes(raw_bytes)

            image = Image.open(io.BytesIO(processed_bytes))
            img_width = image.width
            img_height = image.height
            page_dimensions = [
                {
                    "page": 1,
                    "width": img_width,
                    "height": img_height,
                    "unit": "pixels",
                }
            ]

            # ── PASS 1: OCR + Structure in ORIGINAL language ──
            data = await self._ocr_with_retry(processed_bytes, mime)

            if not data:
                return ParsedContent(
                    text="Vision OCR returned no parseable results.",
                    language="und",
                    confidence_score=0,
                )

            # Report ACTUAL confidence — no boosting
            conf = data.get("confidence_score", 70)
            if isinstance(conf, float) and conf <= 1.0:
                conf = int(conf * 100)
            conf = max(1, min(100, int(conf)))

            text_original = data.get("text_original", "")
            header_fields = data.get("header_fields", {})
            line_items = data.get("line_items") or []
            source_regions = data.get("source_regions") or {"fields": [], "line_items": []}
            detected_language = data.get("detected_language", "und")

            # ── PASS 2: Extract word-level bounding boxes for color mapping ──
            print("  🎯 Pass 2: Extracting word-level bounding boxes...")
            word_boxes = await self._extract_word_boxes(processed_bytes, img_width, img_height)
            print(f"  📍 Extracted {len(word_boxes)} word-level boxes")

            return ParsedContent(
                text=text_original,
                tables=line_items,
                page_dimensions=page_dimensions,
                source_regions=source_regions,
                metadata={
                    "source": "ImageParser",
                    "extraction_method": f"{settings.GEMINI_VISION_MODEL}_ocr",
                    "document_type": data.get("document_type", "unknown"),
                    "supplier": header_fields.get("supplier", ""),
                    "date": header_fields.get("document_date", header_fields.get("date_1_value", "")),
                    "notes": header_fields.get("notes", ""),
                    "text_original": text_original,
                    "is_handwritten": False,
                    "page_dimensions": page_dimensions,
                    "source_regions": source_regions,
                    "word_boxes": word_boxes,  # ← CRITICAL: enables color-coded mapping
                    "extracted_json": {
                        "header_fields": header_fields,
                        "line_items": line_items,
                        "additional_fields": data.get("additional_fields", []),
                        "document_type": data.get("document_type", "unknown"),
                        "supplier": header_fields.get("supplier", ""),
                        "date": header_fields.get("document_date", header_fields.get("date_1_value", "")),
                        "notes": header_fields.get("notes", ""),
                    },
                },
                confidence_score=conf,
                language=detected_language,
            )

        except Exception as e:
            return ParsedContent(
                text=f"Vision OCR failed: {str(e)}",
                language="und",
                confidence_score=0,
            )

    # ──────────────────────────────────────────────────────────────────
    # PASS 2: Word-level bounding box extraction
    # ──────────────────────────────────────────────────────────────────

    async def _extract_word_boxes(self, image_bytes: bytes, img_width: int, img_height: int) -> list:
        """
        Second-pass Vision AI call focused ONLY on getting word-level bounding boxes.
        Returns boxes in the SAME format as PyMuPDF's get_text("words") — normalized [0,1].
        This gives images the same mapping quality as digital PDFs.
        """
        try:
            img = Image.open(io.BytesIO(image_bytes))

            prompt = """You are a text-detection engine. Your ONLY job is to find every word/text-segment in this image and return its bounding box.

For EVERY visible text element in this image (every word, number, symbol, label), return:
- "text": the exact characters
- "x": left edge x-coordinate (0-1000 scale, where 0=left edge, 1000=right edge)  
- "y": top edge y-coordinate (0-1000 scale, where 0=top edge, 1000=bottom edge)
- "w": width (0-1000 scale)
- "h": height (0-1000 scale)

RULES:
1. Split text into logical segments (individual words or short phrases that appear together)
2. Be EXHAUSTIVE — include every visible text, number, label, header, footer
3. Coordinates must be PRECISE — the box should tightly wrap just the text
4. Process left-to-right, top-to-bottom
5. Include table cell contents as individual entries
6. Do NOT skip small text like phone numbers, dates, or codes

Return JSON: {"words": [{"text": "Invoice", "x": 400, "y": 20, "w": 200, "h": 40}, ...]}"""

            config_params = {
                "temperature": 0.0,
                "max_output_tokens": 16384,
                "response_mime_type": "application/json",
            }

            response = await self.client.aio.models.generate_content(
                model=settings.GEMINI_VISION_MODEL,
                contents=[prompt, img],
                config=genai.types.GenerateContentConfig(**config_params)
            )

            raw = None
            try:
                raw = response.text
            except (ValueError, AttributeError):
                if hasattr(response, 'candidates') and response.candidates:
                    for part in response.candidates[0].content.parts:
                        if hasattr(part, 'text') and part.text:
                            raw = part.text
                            break

            if not raw:
                print("  ⚠️ Word-box extraction returned empty response")
                return []

            data = extract_json_from_response(raw)
            if not data:
                print("  ⚠️ Word-box extraction: JSON parse failed")
                return []

            words_raw = data.get("words", [])
            if not words_raw:
                print("  ⚠️ Word-box extraction: no words array in response")
                return []

            # Convert from 0-1000 scale to normalized 0-1 scale (same as PyMuPDF word_boxes)
            word_boxes = []
            for w in words_raw:
                text = str(w.get("text", "")).strip()
                if not text:
                    continue
                try:
                    x = float(w.get("x", 0)) / 1000.0
                    y = float(w.get("y", 0)) / 1000.0
                    width = float(w.get("w", w.get("width", 0))) / 1000.0
                    height = float(w.get("h", w.get("height", 0))) / 1000.0

                    # Validate: must be inside the page and have positive dimensions
                    if width <= 0.001 or height <= 0.001:
                        continue
                    if x < 0 or y < 0 or x > 1 or y > 1:
                        continue

                    word_boxes.append({
                        "page": 1,
                        "text": text,
                        "x": round(max(0, x), 6),
                        "y": round(max(0, y), 6),
                        "width": round(min(1.0, width), 6),
                        "height": round(min(1.0, height), 6),
                        "normalized": True,
                    })
                except (TypeError, ValueError):
                    continue

            return word_boxes

        except Exception as e:
            print(f"  ⚠️ Word-box extraction failed: {str(e)}")
            # Non-fatal — color mapping will fall back to AI-provided regions
            return []

    # ──────────────────────────────────────────────────────────────────
    # PASS 1: OCR + Structure extraction
    # ──────────────────────────────────────────────────────────────────

    async def _ocr_with_retry(
        self, image_bytes: bytes, mime: str, is_handwritten: bool = False, max_retries: int = 3
    ) -> dict:
        """OCR with retry on parse failure. Tries JSON mode first, then plain text mode."""
        for attempt in range(max_retries + 1):
            prompt = self._build_ocr_prompt(is_handwritten, attempt > 0)
            use_json_mode = attempt < 2  # First 2 attempts use JSON mode, then fall back

            try:
                img = Image.open(io.BytesIO(image_bytes))

                config_params = {
                    "temperature": 0.0,
                    "max_output_tokens": 16384,
                }

                # Use JSON response mode for reliable parsing
                if use_json_mode:
                    config_params["response_mime_type"] = "application/json"

                response = await self.client.aio.models.generate_content(
                    model=settings.GEMINI_VISION_MODEL,
                    contents=[prompt, img],
                    config=genai.types.GenerateContentConfig(**config_params)
                )

                # Handle potential None response
                raw = None
                try:
                    raw = response.text
                except (ValueError, AttributeError):
                    # Some models return no text (e.g., safety filters)
                    if hasattr(response, 'candidates') and response.candidates:
                        for part in response.candidates[0].content.parts:
                            if hasattr(part, 'text') and part.text:
                                raw = part.text
                                break

                if not raw:
                    print(f"  ⚠️ Image attempt {attempt + 1}: Empty response from model")
                    continue

                data = extract_json_from_response(raw)

                if not data:
                    # Log first 500 chars of raw response for debugging
                    preview = raw[:500].replace('\n', '\\n')
                    print(f"  ⚠️ Image attempt {attempt + 1}: JSON parse failed")
                    print(f"     Raw response preview: {preview}")
                    continue

                conf = data.get("confidence_score", 70)
                if isinstance(conf, float) and conf <= 1.0:
                    conf = int(conf * 100)
                data["confidence_score"] = max(1, min(100, int(conf)))

                print(f"  ✅ Image OCR: confidence {data['confidence_score']}% (attempt {attempt + 1})")
                return data

            except Exception as e:
                error_msg = str(e)
                print(f"  ❌ Attempt {attempt + 1} error: {error_msg}")

                # If JSON mode is not supported for this model, retry without it
                if "response_mime_type" in error_msg.lower() or "json" in error_msg.lower():
                    print(f"     JSON mode not supported, falling back to text mode...")
                    use_json_mode = False
                    # Retry this attempt without JSON mode
                    try:
                        img = Image.open(io.BytesIO(image_bytes))
                        response = await self.client.aio.models.generate_content(
                            model=settings.GEMINI_VISION_MODEL,
                            contents=[prompt, img],
                            config=genai.types.GenerateContentConfig(
                                temperature=0.0,
                                max_output_tokens=16384,
                            )
                        )
                        raw = response.text if response.text else None
                        if raw:
                            data = extract_json_from_response(raw)
                            if data:
                                conf = data.get("confidence_score", 70)
                                if isinstance(conf, float) and conf <= 1.0:
                                    conf = int(conf * 100)
                                data["confidence_score"] = max(1, min(100, int(conf)))
                                print(f"  ✅ Image OCR (text mode): confidence {data['confidence_score']}% (attempt {attempt + 1})")
                                return data
                    except Exception as fallback_err:
                        print(f"  ❌ Text mode fallback also failed: {str(fallback_err)}")

                if attempt == max_retries:
                    return None

        return None

    def _build_ocr_prompt(self, is_handwritten: bool, is_retry: bool) -> str:
        """
        Build a high-accuracy, LANGUAGE-AGNOSTIC OCR prompt.

        Key design decisions:
        - Does NOT assume any specific language — auto-detects from the document
        - Does NOT include a domain-specific glossary (which confuses the model for non-Japanese docs)
        - Focuses the model's full attention on precise character-by-character reading
        - Asks for the detected_language so downstream logic can adapt
        """
        handwritten_note = ""
        if is_handwritten:
            handwritten_note = """
This document contains HANDWRITTEN text. Pay extra attention to:
- Characters written loosely or connected
- Numbers: carefully distinguish 1/7, 6/0, 5/S, 8/B
- Decimal points vs commas (European formats use comma as decimal separator)
- Currency symbols: $, €, £, ¥
"""

        retry_note = ""
        if is_retry:
            retry_note = """
RETRY: Previous attempt failed. Ensure valid JSON output with all brackets matched.
Double-check every number, every price, every quantity. Do NOT skip any table rows.
"""

        return f"""You are an ultra-precise OCR engine. Your job is to extract EVERY piece of text from this document image with 100% character-level accuracy.
{handwritten_note}{retry_note}

STEP 1 — OBSERVE: Look at the entire document carefully. Identify:
- The language of the document (English, Japanese, French, German, etc.)
- The document type (invoice, purchase order, quotation, receipt, etc.)
- The overall layout (header fields at top, table in middle, footer at bottom)

STEP 2 — EXTRACT: Read EVERY character exactly as printed/written. Follow these critical rules:

CRITICAL RULES FOR 100% ACCURACY:
1. Read ALL text in its ORIGINAL language. Do NOT translate anything.
2. Numbers and amounts: Copy EXACTLY as shown, including decimal points, commas, and currency symbols.
   - "$1,600" stays as "$1,600" (do NOT change to "1600")
   - "750,52 €" stays as "750,52 €"
   - "24.95" stays as "24.95"
3. Company names and proper nouns: Copy character-for-character. Do NOT paraphrase.
4. Table rows: Capture EVERY single row with ALL columns. Do NOT skip any rows, even if they look similar.
5. If a field has no value, use an empty string "" — do NOT guess or hallucinate values.
6. Phone numbers, email addresses, account numbers: Copy exactly including dashes, spaces, dots.
7. Addresses: Copy the full address exactly as written.
8. Tax calculations: Read the exact percentage and amount shown.

STEP 3 — STRUCTURE: Organize the extracted data into this JSON format:

{{"detected_language": "the ISO language code of the document (e.g. en, ja, fr, de)",
"text_original": "Complete verbatim transcription of ALL visible text in original language",
"document_type": "invoice | purchase_order | delivery_note | quotation | receipt | other",
"header_fields": {{
  "document_title": "exact title as written (e.g. INVOICE, SALES INVOICE, Purchase Order, 発注書)",
  "document_number": "exact document/reference number",
  "po_number": "PO number if this is a purchase order",
  "invoice_number": "invoice number if this is an invoice",
  "document_date": "primary date on the document",
  "due_date": "payment due date if shown",
  "delivery_date": "delivery/shipping date if shown",
  "supplier": "seller / vendor / issuing company name as written",
  "buyer": "buyer / customer / 'bill to' / 'issued to' party as written",
  "ship_to": "shipping address if different from buyer",
  "bill_to": "billing address if shown",
  "contact_info": "phone, fax, email of the issuing party",
  "buyer_contact": "phone, email, address of the buyer",
  "payment_terms": "payment terms if shown",
  "payment_method": "payment method if shown (e.g. Cash, Card, Bank Transfer)",
  "bank_details": "bank name, account number if shown",
  "currency": "currency used (USD, EUR, JPY, etc.)",
  "subtotal": "subtotal amount before tax",
  "tax_rate": "tax percentage if shown",
  "tax_amount": "tax amount if shown",
  "discount": "discount amount if shown",
  "total_amount": "grand total / final amount",
  "person_in_charge": "name of person / signatory",
  "notes": "any remarks, terms & conditions, or notes"
}},
"line_items": [
  {{
    "item_number": "row/serial number if shown",
    "description": "product name or service description in original language",
    "product_code": "product/item code if present",
    "quantity": "quantity as shown",
    "unit": "unit of measurement if specified",
    "unit_price": "price per unit as shown (include currency symbol if present)",
    "amount": "line total as shown (include currency symbol if present)",
    "remarks": "any per-line notes"
  }}
],
"additional_fields": [
  {{"key": "field_name", "label": "original label as written", "value": "value as written"}}
],
"source_regions": {{
  "fields": [
    {{"field_key": "supplier", "text": "exact source text", "page": 1, "x": 100, "y": 120, "width": 180, "height": 30}}
  ],
  "line_items": [
    {{"row_number": 1, "field_key": "description", "text": "exact source text", "page": 1, "x": 90, "y": 320, "width": 240, "height": 40}}
  ],
  "fragments": [
    {{"text": "individual text block detected", "x": 100, "y": 100, "width": 200, "height": 50}}
  ]
}},
"confidence_score": 95
}}

FINAL RULES:
1. Coordinates MUST be integers in the range [0, 1000] (normalized to image dimensions).
2. Provide raw 'fragments' for EVERY significant text block to ensure 100% mapping coverage.
3. Be EXHAUSTIVE: it is better to include a field with low confidence than to omit it entirely.
4. Report TRUE confidence based on text clarity: 95-100 for crisp digital text, 70-85 for scans, 50-70 for poor quality."""
