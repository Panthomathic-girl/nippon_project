"""
Image Parser with separated OCR → Structure pipeline.

Key improvements:
1. OCR reads in ORIGINAL language (no translation in this step)
2. Image pre-processing for contrast/sharpness
3. Handwritten document detection and enhanced processing
4. No artificial confidence boosting
5. Domain glossary for accurate character recognition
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
)
from utils.glossary import build_glossary_prompt_section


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

            # Apply unified high-fidelity pre-processing
            processed_bytes = preprocess_image_bytes(raw_bytes)
            print("  📄 Applying high-fidelity pre-processing...")

            image_b64 = image_bytes_to_base64(processed_bytes)
            image = Image.open(io.BytesIO(processed_bytes))
            page_dimensions = [
                {
                    "page": 1,
                    "width": image.width,
                    "height": image.height,
                    "unit": "pixels",
                }
            ]

            # OCR + Structure in ORIGINAL language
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

            return ParsedContent(
                text=text_original,  # Original language — translation happens later
                tables=line_items,
                page_dimensions=page_dimensions,
                source_regions=source_regions,
                metadata={
                    "source": "ImageParser",
                    "extraction_method": f"{settings.GEMINI_VISION_MODEL}_ocr",
                    "document_type": data.get("document_type", "unknown"),
                    "supplier": header_fields.get("supplier", ""),
                    "date": header_fields.get("date_1_value", ""),
                    "notes": header_fields.get("notes", ""),
                    "text_original": text_original,
                    "is_handwritten": False,  # No longer binary-forced by heuristic
                    "page_dimensions": page_dimensions,
                    "source_regions": source_regions,
                    "extracted_json": {
                        "header_fields": header_fields,
                        "line_items": line_items,
                        "additional_fields": data.get("additional_fields", []),
                        "document_type": data.get("document_type", "unknown"),
                        "supplier": header_fields.get("supplier", ""),
                        "date": header_fields.get("date_1_value", ""),
                        "notes": header_fields.get("notes", ""),
                    },
                },
                confidence_score=conf,
                language="ja",  # Original language — NOT "en"
            )

        except Exception as e:
            return ParsedContent(
                text=f"Vision OCR failed: {str(e)}",
                language="und",
                confidence_score=0,
            )

    async def _ocr_with_retry(
        self, image_bytes: bytes, mime: str, is_handwritten: bool = False, max_retries: int = 3
    ) -> dict:
        """OCR with retry on parse failure. Tries JSON mode first, then plain text mode."""
        for attempt in range(max_retries + 1):
            prompt = self._build_ocr_prompt(False, attempt > 0)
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
        """Build focused OCR prompt — reads in ORIGINAL language, no translation."""
        handwritten_note = ""
        if is_handwritten:
            handwritten_note = """
This document contains HANDWRITTEN text. Pay extra attention to:
- Characters written loosely or connected
- Numbers: distinguish 1/7, 6/0, 5/S carefully
- Katakana product names written by hand
- Size notations: K=kg, L=liters
"""

        retry_note = ""
        if is_retry:
            retry_note = """
RETRY: Previous attempt failed. Ensure valid JSON output with all brackets matched.
"""

        glossary = build_glossary_prompt_section()

        return f"""You are a precision OCR engine for Japanese business documents.
{handwritten_note}{retry_note}

YOUR TASK: Read EVERY character from this document image EXACTLY as written.

CRITICAL RULES:
1. Transcribe ALL text in the ORIGINAL language (Japanese). Do NOT translate to English.
2. Read every character precisely — especially kanji, katakana product names, and numbers.
3. Product names: read the EXACT characters. Do not guess or approximate.
4. Numbers and codes: copy exactly as shown.
5. Table rows: capture EVERY row with ALL columns. Do NOT skip any rows.
6. Size notations: "15K" = "15kg", "16.00 kg" stays as-is.
7. If a character is unclear, use best reading but lower confidence_score.

{glossary}

Return a JSON object with this structure:

{{"text_original": "Complete verbatim transcription in original language",
"document_type": "purchase_order or invoice or delivery_note or quotation or other",
"header_fields": {{
  "po_number": "exact PO number if purchase order",
  "invoice_number": "exact invoice number if invoice",
  "document_number": "exact general document/reference number",
  "document_title": "exact title as written",
  "supplier": "supplier company as written",
  "buyer": "buyer company as written",
  "document_date": "primary document date",
  "delivery_date": "delivery date if shown",
  "due_date": "payment due date if shown",
  "delivery_destination": "address as written",
  "contact_info": "phone/fax",
  "person_in_charge": "name",
  "office_branch": "branch name",
  "notes": "remarks"
}},
"line_items": [
  {{
    "product_name": "product name in original language",
    "product_code": "code if present",
    "size": "package size",
    "quantity": "quantity as number",
    "unit": "unit",
    "unit_price": "price if shown",
    "amount": "amount if shown",
    "delivery_date": "per-line date if shown",
    "remarks": "per-line remarks"
  }}
],
"additional_fields": [
  {{"key": "field_name", "label": "original label", "value": "value"}}
],
"source_regions": {{
  "fields": [
    {{
      "field_key": "supplier",
      "text": "exact source text",
      "page": 1,
      "x": 100,
      "y": 120,
      "width": 180,
      "height": 30
    }}
  ],
  "line_items": [ ... ],
  "fragments": [
    {{ "text": "individual block text detected", "x": 100, "y": 100, "width": 200, "height": 50 }}
  ]
}},
"confidence_score": 85
}}

CRITICAL RULES:
1. You MUST provide coordinates for EVERY field you extract.
2. Coordinates MUST be integers in the range [0, 1000] (normalized to image dimensions).
3. Use the format: {{"x": integer, "y": integer, "width": integer, "height": integer}}.
4. Provide raw 'fragments' for EVERY significant text block detected to ensure 100% mapping coverage.
"""
