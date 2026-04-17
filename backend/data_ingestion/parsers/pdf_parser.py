"""
PDF Parser with separated OCR → Translation → Structuring pipeline.

Key improvements over previous version:
1. OCR and Translation are SEPARATE steps (no combined mega-prompt)
2. Image pre-processing for improved scan quality
3. No artificial confidence boosting
4. No page limit (processes all pages)
5. Domain glossary integration
"""

import fitz  # PyMuPDF
import pdfplumber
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
from utils.glossary import build_glossary_prompt_section, apply_glossary_to_dict


class PDFParser(BaseParser):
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
        text = ""
        tables = []
        page_dimensions = []
        word_boxes = []

        # --- Digital text extraction ---
        try:
            doc = fitz.open(file_path)
            for page_index, page in enumerate(doc, start=1):
                text += page.get_text()
                page_dimensions.append(
                    {
                        "page": page_index,
                        "width": round(page.rect.width, 2),
                        "height": round(page.rect.height, 2),
                        "unit": "points",
                    }
                )
                for word in page.get_text("words"):
                    x0, y0, x1, y1, token, *_ = word
                    if not token or not str(token).strip():
                        continue
                    word_boxes.append(
                        {
                            "page": page_index,
                            "text": str(token),
                            "x": round(x0 / page.rect.width, 6) if page.rect.width else 0,
                            "y": round(y0 / page.rect.height, 6) if page.rect.height else 0,
                            "width": round((x1 - x0) / page.rect.width, 6) if page.rect.width else 0,
                            "height": round((y1 - y0) / page.rect.height, 6) if page.rect.height else 0,
                            "normalized": True,
                        }
                    )
            doc.close()
        except Exception:
            text = ""

        try:
            with pdfplumber.open(file_path) as pdf:
                for page in pdf.pages:
                    table = page.extract_table()
                    if table:
                        tables.append({"page": page.page_number, "data": table})
        except Exception:
            pass

        # --- Decide: digital vs scanned ---
        clean_text = text.strip()
        is_scanned = not clean_text or len(clean_text) < 30

        if not is_scanned:
            # Also check if text is mostly garbage (common with scanned PDFs that
            # have thin embedded text layers)
            printable_ratio = sum(1 for c in clean_text if c.isprintable()) / max(len(clean_text), 1)
            if printable_ratio < 0.5:
                is_scanned = True

        if is_scanned:
            print("📄 Scanned PDF detected — using Vision AI for OCR...")
            return await self._vision_ocr_pipeline(file_path)

        return ParsedContent(
            text=text,
            tables=tables,
            metadata={
                "source": "PDFParser",
                "extraction_method": "digital",
                "page_dimensions": page_dimensions,
                "word_boxes": word_boxes,
                "source_regions": {"fields": [], "line_items": []},
            },
            page_dimensions=page_dimensions,
            source_regions={"fields": [], "line_items": []},
            confidence_score=95,
        )

    async def _vision_ocr_pipeline(self, file_path: str) -> ParsedContent:
        """
        Improved pipeline: 
        Step 1: Pre-process image
        Step 2: Vision AI reads text IN ORIGINAL LANGUAGE (OCR only)
        Step 3: Vision AI structures the OCR'd text into fields (still original language)
        
        Translation happens LATER in the service pipeline via translator.py
        """
        if not self.client:
            return ParsedContent(
                text="Scanned PDF but GOOGLE_API_KEY or GEMINI_VISION_MODEL missing.",
                language="und",
                confidence_score=0,
            )

        try:
            doc = fitz.open(file_path)
            all_results = []
            page_dimensions = []

            # Process ALL pages (removed the 5-page limit)
            for page_num in range(len(doc)):
                page = doc[page_num]
                pix = page.get_pixmap(dpi=300)
                raw_image_bytes = pix.tobytes("png")
                page_dimensions.append(
                    {
                        "page": page_num + 1,
                        "width": pix.width,
                        "height": pix.height,
                        "unit": "pixels",
                    }
                )

                # Detect if handwritten and apply appropriate pre-processing
                is_handwritten = detect_is_handwritten(raw_image_bytes)
                if is_handwritten:
                    processed_bytes = preprocess_for_handwritten(raw_image_bytes)
                    print(f"  ✍️  Page {page_num + 1}: Handwritten document detected, applying enhanced pre-processing")
                else:
                    processed_bytes = preprocess_image_bytes(raw_image_bytes)
                    print(f"  📄 Page {page_num + 1}: Typed document, applying standard pre-processing")

                # Step 2: OCR + Structure (in ORIGINAL language — no translation!)
                page_data = await self._ocr_and_structure(processed_bytes, page_num, is_handwritten)
                if page_data:
                    all_results.append(page_data)

            doc.close()

            if not all_results:
                return ParsedContent(
                    text="No results from Vision OCR extraction.",
                    language="und",
                    confidence_score=0,
                )

            # Merge results from all pages
            return self._merge_page_results(all_results, page_dimensions)

        except Exception as e:
            return ParsedContent(
                text=f"Vision OCR failed: {str(e)}",
                metadata={"source": "PDFParser", "error": str(e)},
                language="und",
                confidence_score=0,
            )

    async def _ocr_and_structure(
        self, image_bytes: bytes, page_num: int, is_handwritten: bool, max_retries: int = 2
    ) -> dict:
        """
        OCR + Structure extraction in ORIGINAL language.
        Does NOT translate — that's the translator's job.
        Retries only on parse failure, not on confidence threshold.
        """
        for attempt in range(max_retries + 1):
            prompt = self._build_ocr_prompt(page_num, is_handwritten, attempt > 0)
            use_json_mode = attempt < 2  # First 2 attempts use JSON mode

            try:
                from PIL import Image
                import io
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
                    if hasattr(response, 'candidates') and response.candidates:
                        for part in response.candidates[0].content.parts:
                            if hasattr(part, 'text') and part.text:
                                raw = part.text
                                break

                if not raw:
                    print(f"  ⚠️ Page {page_num + 1}, attempt {attempt + 1}: Empty response from model")
                    continue

                data = extract_json_from_response(raw)

                if not data:
                    preview = raw[:500].replace('\n', '\\n')
                    print(f"  ⚠️ Page {page_num + 1}, attempt {attempt + 1}: JSON parse failed")
                    print(f"     Raw response preview: {preview}")
                    continue

                # Report ACTUAL confidence — no artificial boosting
                conf = data.get("confidence_score", 70)
                if isinstance(conf, float) and conf <= 1.0:
                    conf = int(conf * 100)
                conf = max(1, min(100, int(conf)))
                data["confidence_score"] = conf

                print(f"  ✅ Page {page_num + 1}: OCR confidence {conf}% (attempt {attempt + 1})")
                return data

            except Exception as e:
                error_msg = str(e)
                print(f"  ❌ Page {page_num + 1}, attempt {attempt + 1} error: {error_msg}")

                # If JSON mode not supported, retry without it
                if "response_mime_type" in error_msg.lower() or "json" in error_msg.lower():
                    print(f"     JSON mode not supported, falling back to text mode...")
                    try:
                        from PIL import Image
                        import io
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
                                print(f"  ✅ Page {page_num + 1}: OCR confidence {data['confidence_score']}% (text mode, attempt {attempt + 1})")
                                return data
                    except Exception as fallback_err:
                        print(f"  ❌ Text mode fallback also failed: {str(fallback_err)}")

                if attempt == max_retries:
                    return None

        return None

    def _build_ocr_prompt(self, page_num: int, is_handwritten: bool, is_retry: bool) -> str:
        """
        Build a focused OCR-only prompt. 
        KEY CHANGE: Does NOT ask for translation — only reads and structures in original language.
        """
        handwritten_note = ""
        if is_handwritten:
            handwritten_note = """
This document contains HANDWRITTEN text. Pay extra attention to:
- Characters that may be written loosely or connected
- Numbers that may look similar (1/7, 6/0, 5/S)
- Katakana product names written by hand
- Size notations like K=kg, L=liters
"""

        retry_note = ""
        if is_retry:
            retry_note = """
RETRY: Your previous OCR attempt failed to produce valid JSON. This time:
- Be extra careful with every character
- Make sure JSON is valid (check all brackets and quotes)
- Do NOT skip any rows in tables
"""

        glossary_section = build_glossary_prompt_section()

        return f"""You are a precision OCR engine for Japanese business documents. Page {page_num + 1}.
{handwritten_note}{retry_note}

YOUR TASK: Read EVERY character from this document image EXACTLY as written.

CRITICAL RULES:
1. Transcribe ALL text in the ORIGINAL language (Japanese). Do NOT translate to English.
2. Read every character precisely — especially kanji, katakana product names, and numbers.
3. For product names: read the EXACT characters written. Look for common patterns: "ハイポン" (Hi-Pon), "ファイン" (Fine), "ケンエース" (Ken Ace), "DANシリコンセラ".
4. Do NOT hallucinate based on footer text. The line items are always in the central table.
5. Ignore boilerplate text like "受発分の納期が遅れる場合は..." from line items. That is NOT a product name.
6. Table rows: capture EVERY row with ALL columns. Do NOT skip any rows.
7. Size notations: "15K" means "15kg", "16.00 kg" stays as "16.00 kg".
8. If a character is unclear, use your best reading but lower your confidence_score.

{glossary_section}

Return a JSON object with this structure:

{{"text_original": "Complete verbatim transcription of ALL text in original language",
"document_type": "purchase_order" or "invoice" or "delivery_note" or "quotation" or "other",
"header_fields": {{
  "document_number": "exact number as written",
  "document_title": "exact title as written (e.g. 発注書)",
  "supplier": "supplier/seller company name as written",
  "buyer": "buyer/customer company name as written",
  "date_1_label": "label of first date field as written",
  "date_1_value": "value of first date field",
  "date_2_label": "label of second date field as written (if any)",
  "date_2_value": "value of second date field (if any)",
  "delivery_destination": "delivery address as written",
  "contact_info": "phone/fax numbers as written",
  "person_in_charge": "name of person in charge",
  "office_branch": "branch/office name",
  "notes": "any notes or remarks as written"
}},
"line_items": [
  {{
    "product_name": "exact product name as written in original language",
    "product_code": "model/product code if present",
    "size": "package size as written (e.g. 16.00 kg)",
    "quantity": "order quantity as a number",
    "unit": "unit if specified",
    "unit_price": "price if shown",
    "amount": "total amount if shown",
    "delivery_date": "delivery date if shown per line",
    "remarks": "any per-line remarks"
  }}
],
"additional_fields": [
  {{"key": "field_name", "label": "label as written in original", "value": "value as written"}}
],
"source_regions": {{
  "fields": [
    {{
      "field_key": "supplier",
      "label": "supplier",
      "text": "exact source text from the page",
      "page": {page_num + 1},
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
      "page": {page_num + 1},
      "x": 0.09,
      "y": 0.32,
      "width": 0.24,
      "height": 0.04,
      "normalized": true
    }}
  ]
}},
"confidence_score": 85,
"page_number": {page_num + 1}
}}"""

    def _merge_page_results(self, results: list, page_dimensions: list[dict]) -> ParsedContent:
        """Merge OCR results from multiple pages into a single ParsedContent."""
        merged_text_parts = []
        merged_line_items = []
        all_additional_fields = []
        merged_field_regions = []
        merged_line_item_regions = []

        # Use first page's header as the document header
        first = results[0]
        header_fields = first.get("header_fields", {})
        doc_type = first.get("document_type", "unknown")

        # Collect confidence scores (REAL, not boosted)
        confidences = [r.get("confidence_score", 70) for r in results]
        avg_confidence = sum(confidences) // len(confidences) if confidences else 70

        for r in results:
            text = r.get("text_original", "")
            if text:
                merged_text_parts.append(text)

            items = r.get("line_items") or []
            if items:
                merged_line_items.extend(items)

            extra = r.get("additional_fields") or []
            if extra:
                all_additional_fields.extend(extra)

            source_regions = r.get("source_regions") or {}
            if isinstance(source_regions, dict):
                for field_region in source_regions.get("fields") or []:
                    if isinstance(field_region, dict):
                        merged_field_regions.append(field_region)
                for item_region in source_regions.get("line_items") or []:
                    if isinstance(item_region, dict):
                        merged_line_item_regions.append(item_region)

        merged_text = "\n\n".join(merged_text_parts)
        source_regions = {
            "fields": merged_field_regions,
            "line_items": merged_line_item_regions,
        }

        return ParsedContent(
            text=merged_text,  # Original language text — translator will handle English
            tables=merged_line_items,
            page_dimensions=page_dimensions,
            source_regions=source_regions,
            metadata={
                "source": "PDFParser",
                "extraction_method": f"{settings.GEMINI_VISION_MODEL}_ocr",
                "document_type": doc_type,
                "text_original": merged_text,
                "pages_processed": len(results),
                "per_page_confidence": confidences,
                "page_dimensions": page_dimensions,
                "source_regions": source_regions,
                "extracted_json": {
                    "header_fields": header_fields,
                    "line_items": merged_line_items,
                    "additional_fields": all_additional_fields,
                    "document_type": doc_type,
                    "supplier": header_fields.get("supplier", ""),
                    "date": header_fields.get("date_1_value", ""),
                    "notes": header_fields.get("notes", ""),
                },
            },
            confidence_score=avg_confidence,
            language="ja",  # Original language — NOT "en" yet
        )
