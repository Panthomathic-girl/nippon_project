"""
Image Parser with separated OCR → Structure pipeline.

Key improvements:
1. OCR reads in ORIGINAL language (no translation in this step)
2. Image pre-processing for contrast/sharpness
3. Handwritten document detection and enhanced processing
4. No artificial confidence boosting
5. Domain glossary for accurate character recognition
"""

import io
from PIL import Image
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
        if settings.GROQ_API_KEY:
            self.client = Groq(api_key=settings.GROQ_API_KEY)
        else:
            self.client = None

    async def parse(self, file_path: str) -> ParsedContent:
        if not self.client:
            return ParsedContent(text="GROQ_API_KEY is missing.", language="und", confidence_score=0)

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

            # Detect handwritten vs typed and pre-process accordingly
            is_handwritten = detect_is_handwritten(raw_bytes)
            if is_handwritten:
                processed_bytes = preprocess_for_handwritten(raw_bytes)
                print("  ✍️  Handwritten document detected, applying enhanced pre-processing")
            else:
                processed_bytes = preprocess_image_bytes(raw_bytes)
                print("  📄 Typed document, applying standard pre-processing")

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
            data = await self._ocr_with_retry(image_b64, mime, is_handwritten)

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
                    "extraction_method": "vision_ai_ocr",
                    "document_type": data.get("document_type", "unknown"),
                    "supplier": header_fields.get("supplier", ""),
                    "date": header_fields.get("date_1_value", ""),
                    "notes": header_fields.get("notes", ""),
                    "text_original": text_original,
                    "is_handwritten": is_handwritten,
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
        self, image_b64: str, mime: str, is_handwritten: bool, max_retries: int = 2
    ) -> dict:
        """OCR with retry on parse failure."""
        for attempt in range(max_retries + 1):
            prompt = self._build_ocr_prompt(is_handwritten, attempt > 0)

            try:
                response = self.client.chat.completions.create(
                    model="meta-llama/llama-4-scout-17b-16e-instruct",
                    messages=[
                        {
                            "role": "user",
                            "content": [
                                {"type": "text", "text": prompt},
                                {
                                    "type": "image_url",
                                    "image_url": {"url": f"data:{mime};base64,{image_b64}"},
                                },
                            ],
                        }
                    ],
                    temperature=0.02,
                    max_completion_tokens=4096,
                )

                raw = response.choices[0].message.content
                data = extract_json_from_response(raw)

                if not data:
                    print(f"  ⚠️ Image attempt {attempt + 1}: JSON parse failed, retrying...")
                    continue

                conf = data.get("confidence_score", 70)
                if isinstance(conf, float) and conf <= 1.0:
                    conf = int(conf * 100)
                data["confidence_score"] = max(1, min(100, int(conf)))

                print(f"  ✅ Image OCR: confidence {data['confidence_score']}% (attempt {attempt + 1})")
                return data

            except Exception as e:
                print(f"  ❌ Attempt {attempt + 1} error: {str(e)}")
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

RETURN ONLY A SINGLE RAW JSON OBJECT. No markdown. No code blocks.

{{"text_original": "Complete verbatim transcription in original language",
"document_type": "purchase_order" or "invoice" or "delivery_note" or "quotation" or "other",
"header_fields": {{
  "document_number": "exact number",
  "document_title": "exact title as written",
  "supplier": "supplier company as written",
  "buyer": "buyer company as written",
  "date_1_label": "first date field label",
  "date_1_value": "first date value",
  "date_2_label": "second date label if any",
  "date_2_value": "second date value if any",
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
      "label": "supplier",
      "text": "exact source text from the image",
      "page": 1,
      "x": 0.10,
      "y": 0.12,
      "width": 0.18,
      "height": 0.03,
      "normalized": true
    }}
  ],
  "line_items": [
    {{
      "row_number": 1,
      "field_key": "product_name",
      "text": "exact source text from the row",
      "page": 1,
      "x": 0.09,
      "y": 0.32,
      "width": 0.24,
      "height": 0.04,
      "normalized": true
    }}
  ]
}},
"confidence_score": 85
}}"""
