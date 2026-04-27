"""
PDF Parser with separated OCR → Translation → Structuring pipeline.

Key improvements over previous version:
1. OCR and Translation are SEPARATE steps (no combined mega-prompt)
2. Image pre-processing for improved scan quality
3. No artificial confidence boosting
4. No page limit (processes all pages)
5. Domain glossary integration
"""

import pypdf
import io
import requests
import json
from PIL import Image
from groq import Groq
from utils.ai_client import call_ai_async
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
from utils.glossary import build_glossary_prompt_section, apply_glossary_to_dict


class PDFParser(BaseParser):
    def __init__(self):
        self.openai_api_key = settings.OPENAI_API_KEY
        self.ai_model = settings.OPENAI_VISION_MODEL or "gpt-4o"
        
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
            reader = pypdf.PdfReader(file_path)
            for page_index, page in enumerate(reader.pages, start=1):
                page_text = page.extract_text() or ""
                text += page_text
                
                # Get dimensions
                box = page.mediabox
                width = float(box.width)
                height = float(box.height)
                
                page_dimensions.append(
                    {
                        "page": page_index,
                        "width": round(width, 2),
                        "height": round(height, 2),
                        "unit": "points",
                    }
                )
        except Exception as e:
            print(f"Digital extraction failed (pypdf): {e}")
            text = ""

        # Tables extraction is disabled due to pdfplumber being blocked
        tables = []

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
            print("Scanned PDF detected - using Vision AI for OCR...")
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
        if not self.openai_api_key:
            return ParsedContent(
                text="Scanned PDF but OPENAI_API_KEY missing.",
                language="und",
                confidence_score=0,
            )

        try:
            all_results = []
            page_dimensions = []

            reader = pypdf.PdfReader(file_path)
            for page_num, page in enumerate(reader.pages):
                # Attempt to extract image for Vision OCR
                # For scanned PDFs, each page usually contains one large image
                images = page.images
                if not images:
                    print(f"  ⚠️ Page {page_num + 1}: No images found for OCR.")
                    continue
                
                # Use the largest image on the page
                largest_img = max(images, key=lambda i: len(i.data))
                raw_image_bytes = largest_img.data
                
                # Mock dimensions for normalized coordinates
                page_dimensions.append(
                    {
                        "page": page_num + 1,
                        "width": 1000,
                        "height": 1000,
                        "unit": "pixels",
                    }
                )

                processed_bytes = preprocess_image_bytes(raw_image_bytes)
                print(f"  Page {page_num + 1}: OCR image extracted via pypdf.")

                # Step 2: OCR + Structure
                page_data = await self._ocr_and_structure(processed_bytes, page_num)
                if page_data:
                    all_results.append(page_data)

            if not all_results:
                return ParsedContent(
                    text="No results from Vision OCR extraction.",
                    language="und",
                    confidence_score=0,
                )

            # Merge results from all pages
            parsed_content = self._merge_page_results(all_results, page_dimensions)
            
            # NEW: Attach first page preview image
            try:
                import base64
                # Re-extract first page image for preview if not already available
                reader = pypdf.PdfReader(file_path)
                if reader.pages:
                    images = reader.pages[0].images
                    if images:
                        largest = max(images, key=lambda i: len(i.data))
                        parsed_content.preview_image_base64 = base64.b64encode(largest.data).decode("utf-8")
            except:
                pass

            return parsed_content

        except Exception as e:
            return ParsedContent(
                text=f"Vision OCR failed: {str(e)}",
                metadata={"source": "PDFParser", "error": str(e)},
                language="und",
                confidence_score=0,
            )

    async def _ocr_and_structure(
        self, image_bytes: bytes, page_num: int, is_handwritten: bool = False, max_retries: int = 1
    ) -> dict:
        """OCR + Structure extraction via centralized AI client."""
        for attempt in range(max_retries + 1):
            prompt = self._build_ocr_prompt(page_num, False, attempt > 0)
            
            try:
                raw_text = await call_ai_async(prompt, image_bytes=image_bytes, response_mime_type="application/json")
                if not raw_text:
                    continue
                
                data = extract_json_from_response(raw_text)
                if not data:
                    continue
                    
                # Success
                conf = data.get("confidence_score", 70)
                data["confidence_score"] = max(1, min(100, int(conf)))
                print(f"  [OK] Page {page_num + 1}: OCR success (via HTTP)")
                return data

            except Exception as e:
                print(f"  [ERROR] Page {page_num + 1} API Error: {str(e)}")
                if attempt == max_retries:
                    return None
        return None
        return None

    def _build_ocr_prompt(self, page_num: int, is_handwritten: bool, is_retry: bool) -> str:
        """
        Build a high-accuracy, LANGUAGE-AGNOSTIC OCR prompt.
        Auto-detects the document language and extracts all standard fields.
        """
        handwritten_note = ""
        if is_handwritten:
            handwritten_note = """
This document contains HANDWRITTEN text. Pay extra attention to:
- Characters that may be written loosely or connected
- Numbers: carefully distinguish 1/7, 6/0, 5/S, 8/B
- Decimal points vs commas (European formats use comma as decimal separator)
- Currency symbols: $, €, £, ¥
"""

        retry_note = ""
        if is_retry:
            retry_note = """
RETRY: Your previous OCR attempt failed to produce valid JSON. This time:
- Be extra careful with every character
- Make sure JSON is valid (check all brackets and quotes)
- Do NOT skip any rows in tables
"""

        return f"""You are an ultra-precise OCR engine. Page {page_num + 1}.
Your job is to extract EVERY piece of text from this document page with 100% character-level accuracy.
{handwritten_note}{retry_note}

STEP 1 — OBSERVE: Look at the entire page carefully. Identify the language, document type, and layout.

STEP 2 — EXTRACT: Read EVERY character exactly as printed/written. Follow these critical rules:

CRITICAL RULES FOR 100% ACCURACY:
1. Read ALL text in its ORIGINAL language. Do NOT translate anything.
2. Numbers and amounts: Copy EXACTLY as shown, including decimal points, commas, and currency symbols.
3. Company names and proper nouns: Copy character-for-character.
4. Table rows: Capture EVERY single row with ALL columns. Do NOT skip any rows.
5. If a field has no value, use an empty string "" — do NOT guess or hallucinate values.
6. Phone numbers, emails, account numbers: Copy exactly including all formatting.
7. Tax calculations: Read the exact percentage and amount shown.

STEP 3 — STRUCTURE: Organize the extracted data into this JSON format:

{{"detected_language": "ISO language code (e.g. en, ja, fr, de)",
"text_original": "Complete verbatim transcription of ALL visible text in original language",
"document_type": "invoice | purchase_order | delivery_note | quotation | receipt | other",
"header_fields": {{
  "document_title": "exact title as written",
  "document_number": "exact document/reference number",
  "po_number": "PO number if purchase order",
  "invoice_number": "invoice number if invoice",
  "document_date": "primary date on the document",
  "due_date": "payment due date if shown",
  "delivery_date": "delivery/shipping date if shown",
  "supplier": "seller/vendor company name as written",
  "buyer": "buyer/customer party as written",
  "ship_to": "shipping address if shown",
  "bill_to": "billing address if shown",
  "contact_info": "phone, fax, email of the issuing party",
  "payment_terms": "payment terms if shown",
  "payment_method": "payment method if shown",
  "bank_details": "bank name, account number if shown",
  "currency": "currency used",
  "subtotal": "subtotal amount before tax",
  "tax_rate": "tax percentage if shown",
  "tax_amount": "tax amount if shown",
  "total_amount": "grand total / final amount",
  "person_in_charge": "name of person / signatory",
  "notes": "any remarks or notes"
}},
"line_items": [
  {{
    "item_number": "row/serial number if shown",
    "description": "product name or service description in original language",
    "product_code": "product/item code if present",
    "quantity": "quantity as shown",
    "unit": "unit of measurement if specified",
    "unit_price": "price per unit as shown",
    "amount": "line total as shown",
    "remarks": "any per-line notes"
  }}
],
"additional_fields": [
  {{"key": "field_name", "label": "original label as written", "value": "value as written"}}
],
"source_regions": {{
  "fields": [
    {{"field_key": "supplier", "text": "exact source text", "page": {page_num + 1}, "x": 100, "y": 120, "width": 180, "height": 30}}
  ],
  "line_items": [
    {{"row_number": 1, "field_key": "description", "text": "exact source text", "page": {page_num + 1}, "x": 90, "y": 320, "width": 240, "height": 40}}
  ],
  "fragments": [
    {{"text": "all detected text blocks", "x": 100, "y": 100, "width": 200, "height": 50}}
  ]
}},
"confidence_score": 85,
"page_number": {page_num + 1}
}}

FINAL RULES:
1. Coordinates MUST be integers in the range [0, 1000] (normalized to image dimensions).
2. Provide raw 'fragments' for EVERY significant text block.
3. Report TRUE confidence: 95-100 for crisp digital text, 70-85 for scans, 50-70 for poor quality."""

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
                "extraction_method": f"{settings.OPENAI_VISION_MODEL}_ocr",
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
            language=first.get("detected_language", "und"),  # Auto-detected language
        )
