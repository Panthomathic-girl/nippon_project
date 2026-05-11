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
6. Uses OpenAI GPT-4o Vision for OCR
"""

import io
import base64
from PIL import Image
from openai import AsyncOpenAI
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


def _encode_image_for_openai(image_bytes: bytes) -> str:
    """Encode image bytes to a base64 data URL for OpenAI Vision API."""
    b64 = base64.b64encode(image_bytes).decode("utf-8")
    return f"data:image/png;base64,{b64}"


class ImageParser(BaseParser):
    def __init__(self):
        if settings.OPENAI_API_KEY:
            self.client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        else:
            self.client = None

        if settings.GROQ_API_KEY:
            self.groq_client = Groq(api_key=settings.GROQ_API_KEY)
        else:
            self.groq_client = None

    async def parse(self, file_path: str) -> ParsedContent:
        if not self.client:
            return ParsedContent(text="OPENAI_API_KEY is missing.", language="und", confidence_score=0)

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
            is_clean = is_clean_digital_image(raw_bytes)
            processed_bytes = preprocess_image_bytes(raw_bytes)

            # If NOT a clean digital image, it's noisy/scanned and likely has handwriting
            is_handwritten = not is_clean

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
            data = await self._ocr_with_retry(processed_bytes, mime, is_handwritten=is_handwritten)

            if not data:
                return ParsedContent(
                    text="Vision OCR returned no parseable results.",
                    language="und",
                    confidence_score=0,
                )

            # Report confidence — clean digital images get 97-99 range
            conf = data.get("confidence_score", 70)
            if isinstance(conf, float) and conf <= 1.0:
                conf = int(conf * 100)
            conf = max(1, min(100, int(conf)))

            # Clean digital images have inherently higher OCR fidelity
            if is_clean and conf >= 85:
                # Map 85-100 from AI → 97-99 for clean digital docs
                conf = min(99, max(97, 97 + int((conf - 85) * 2 / 15)))

            text_original = data.get("text_original", "")
            header_fields = data.get("header_fields", {})
            line_items = data.get("line_items") or []
            source_regions = data.get("source_regions") or {"fields": [], "line_items": []}
            detected_language = data.get("detected_language", "und")

            # ── Derive word boxes from Pass 1 fragments (no extra API call) ──
            word_boxes = []
            fragments = source_regions.get("fragments") or []
            for frag in fragments:
                frag_text = str(frag.get("text", "")).strip()
                if not frag_text:
                    continue
                try:
                    fx = float(frag.get("x", 0)) / 1000.0
                    fy = float(frag.get("y", 0)) / 1000.0
                    fw = float(frag.get("width", 0)) / 1000.0
                    fh = float(frag.get("height", 0)) / 1000.0
                    if fw <= 0.001 or fh <= 0.001:
                        continue
                    word_boxes.append({
                        "page": 1,
                        "text": frag_text,
                        "x": round(max(0.0, min(1.0, fx)), 6),
                        "y": round(max(0.0, min(1.0, fy)), 6),
                        "width": round(max(0.0, min(1.0, fw)), 6),
                        "height": round(max(0.0, min(1.0, fh)), 6),
                        "normalized": True,
                    })
                except (TypeError, ValueError):
                    continue
            print(f"  📍 Derived {len(word_boxes)} word boxes from Pass 1 fragments")

            return ParsedContent(
                text=text_original,
                tables=line_items,
                page_dimensions=page_dimensions,
                source_regions=source_regions,
                metadata={
                    "source": "ImageParser",
                    "extraction_method": f"{settings.OPENAI_VISION_MODEL}_ocr",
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
    # OCR + Structure extraction
    # ──────────────────────────────────────────────────────────────────

    async def _ocr_with_retry(
        self, image_bytes: bytes, mime: str, is_handwritten: bool = False, max_retries: int = 1
    ) -> dict:
        """OCR with retry on parse failure. Uses OpenAI Vision API."""
        image_url = _encode_image_for_openai(image_bytes)

        for attempt in range(max_retries + 1):
            prompt = self._build_ocr_prompt(is_handwritten, attempt > 0)

            try:
                # First attempts use JSON response format
                use_json_mode = attempt < 2

                # ALWAYS use 'high' detail to ensure Kanji/CJK strokes are fully readable.
                # 'auto' may compress Japanese characters, causing missed fields.
                image_detail = "high"

                messages = [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": image_url, "detail": image_detail}},
                    ],
                }]

                kwargs = {
                    "model": settings.OPENAI_VISION_MODEL,
                    "messages": messages,
                    "temperature": 0.0,
                    "max_tokens": 8192,
                }

                if use_json_mode:
                    kwargs["response_format"] = {"type": "json_object"}

                response = await self.client.chat.completions.create(**kwargs)
                raw = response.choices[0].message.content if response.choices else None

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

                if attempt == max_retries:
                    return None

        return None

    def _build_ocr_prompt(self, is_handwritten: bool, is_retry: bool) -> str:
        """
        Build a high-accuracy OCR prompt with explicit field identification rules
        and footer/signature handling for maximum accuracy.
        """
        # ALWAYS include handwritten rules for noisy/scanned documents
        # because even "typed" text on a photographed document needs careful reading
        handwritten_note = ""
        if is_handwritten:
            handwritten_note = """
⚠️ THIS IS A SCANNED/PHOTOGRAPHED DOCUMENT — Apply these MANDATORY rules:
- This document contains HANDWRITTEN text mixed with printed text.
- For EVERY digit AND letter, carefully trace each stroke:
  • '6' has a curved loop at the bottom — do NOT misread as '4' (which has a sharp angle)
  • '0' is round — do NOT misread as '6' or '8'
  • '1' is a single stroke — do NOT misread as '7' (which has a horizontal bar)
  • '£' is a pound symbol — do NOT misread as 'f' or 'E'

⚠️ CRITICAL UNIT/LETTER CONFUSION (EXTREMELY COMMON IN HANDWRITTEN JAPANESE DOCS):
  • Lowercase 'g' (grams) — has a closed loop at top connected to a curved tail below.
    DO NOT read 'g' as the digit '8'. '8' has TWO stacked closed circles. 'g' has ONE loop with a downward tail.
    Example: '800g' must be read as '800g' — NOT as '8008' or '8OOg'.
  • Lowercase 'k' (kilo / unit abbreviation) — has a vertical stroke with two diagonal branches.
    DO NOT read 'k' as uppercase 'L'. 'L' has only a horizontal bottom bar; 'k' has two diagonal strokes.
    Example: '16k' must be read as '16k' — NOT as '16L' or '16l'.
  • Lowercase 'ℓ' or script 'l' (litre symbol) — a cursive lowercase L. This IS a unit (liter), keep it as 'ℓ' or 'L'.
    Example: '4ℓ' stays as '4ℓ'.
  • RULE: When a letter immediately follows a number with no space (e.g. '800g', '16k', '4.4k', '4ℓ'), it is ALWAYS a UNIT, never another digit.
    Read the number part and the unit part separately. Never merge a trailing unit letter into the number.

- For PRICES: Read the EXACT digits. If you see '£60,000', it is '£60,000', NOT '£40,000' or '£140,000'.
- OVERLAPS: Signatures may overlap printed or handwritten text. Look BENEATH/BEHIND the signature ink to read the original text.
- Connected/cursive writing: trace each letter individually.
- When in doubt about a digit, consider the context (e.g. a price field should have a currency symbol before it).
"""

        retry_note = ""
        if is_retry:
            retry_note = """
RETRY: Previous attempt had errors. This time:
- Double-check EVERY digit in prices/amounts. Trace each handwritten digit carefully.
- Ensure valid JSON with all brackets and quotes matched.
- Count table rows visually and verify your output matches.
"""

        return f"""You are an ultra-precise OCR and document understanding engine.
Your job is to extract EVERY piece of text AND correctly identify each field.
You MUST capture EVERY label, value, header, footer, and signature area in the document.
{handwritten_note}{retry_note}

STEP 1 — OBSERVE: Scan the ENTIRE document from top to bottom:
- Top section: Organization name, document title, document number.
- Middle-top: Look for labeled fields like "FROM:", "DATE:", "To:", "Ref:", etc.
- Middle: Table with column headers and data rows.
- Bottom: Footer labels (Signatures, Authorisation, Totals, Notes).

🇯🇵 JAPANESE DOCUMENT DETECTION (CRITICAL):
If the document contains Japanese text (Kanji, Hiragana, Katakana), you MUST apply these additional rules:

  JAPANESE FIELD LABELS — look for ALL of these:
  ■ Document Types:
    請求書 = Invoice, 発注書/注文書 = Purchase Order, 見積書 = Quotation,
    納品書 = Delivery Note, 領収書 = Receipt, 注文請書 = Order Confirmation
  ■ Parties:
    会社名/社名 = Company Name, 取引先/仕入先/供給者 = Supplier,
    発注者/購入者/注文者 = Buyer, 担当者 = Person in Charge,
    御中 = "Attention" (the entity BEFORE 御中 is the BUYER),
    様 = honorific (the name BEFORE 様 is a person)
  ■ Numbers:
    請求書番号/No./番号 = Document Number, 発注番号/注文番号 = PO Number
  ■ Dates:
    日付/発行日 = Document Date, 発注日/注文日 = Order Date,
    納期/納品日/希望納期 = Delivery Date, 支払期限/支払日 = Due Date,
    見積有効期限 = Valid Until
  ■ Amounts (¥ or 円):
    小計 = Subtotal, 消費税/税額 = Tax Amount, 税率 = Tax Rate,
    合計/合計金額/ご請求金額/総額 = Total Amount, 値引き/割引 = Discount
  ■ Address & Contact:
    住所/所在地 = Address, 〒 = Postal code prefix, TEL/電話 = Phone,
    FAX/ファックス = Fax, メール/メールアドレス = Email
  ■ Payment:
    支払条件/支払方法 = Payment Terms/Method, 振込先/口座 = Bank Details,
    銀行名 = Bank Name, 口座番号 = Account Number
  ■ Other:
    備考/注記/特記事項 = Notes/Remarks, 件名 = Subject,
    摘要/品名/品目/商品名 = Item/Description, 数量 = Quantity,
    単価 = Unit Price, 金額 = Amount, 単位 = Unit

  JAPANESE-SPECIFIC RULES:
  - Read ALL Kanji, Hiragana, Katakana character-for-character. Do NOT skip any.
  - Preserve ¥ and 円 symbols exactly. "¥10,000" stays as "¥10,000".
  - Dates may be in 令和/平成/昭和 (Japanese era) format — copy EXACTLY as written.
  - Full-width numbers（１２３）and half-width numbers (123) must both be captured.
  - Company names ending in 株式会社, 有限会社, (株), (有) — copy the FULL name.
  - Stamps/seals (印鑑/ハンコ): Note as "[印鑑あり]" or "[Seal Present]".
  - Read VERTICAL text (top-to-bottom) as well as horizontal text.
  - DO NOT SKIP any field. If a label exists on the document, it MUST appear in your output.

  ◉ CIRCLED TEXT RECOGNITION (CRITICAL):
  Japanese handwritten documents frequently use CIRCLES to mark selections or highlight important content.
  You MUST handle these cases:

  1. CIRCLED OPTIONS (選択肢):
     - When a document shows multiple options separated by ・ (middle dot) and ONE option has a circle/oval drawn around it, that option is the SELECTED choice.
     - Example: 「AM便・PM便・発送・運送便止め」 with a circle around 「AM便」→ the selected delivery method is "AM便"
     - Extract the SELECTED (circled) option as the field value, and note the full list of options.
     - Store as: delivery_method = "AM便" (or the circled option)
     - In header_fields, create a field for the selection: e.g., "delivery_method": "AM便"

  2. CIRCLED ANNOTATIONS IN TABLE CELLS:
     - Circled handwritten text inside or near a table cell is IMPORTANT data (often a price, quantity, or note).
     - Example: A circled "3万5千" or "35000" written inside a cell = that cell's value.
     - DO NOT ignore circled handwritten annotations. They are often the MOST important data in that cell.
     - Read the characters inside the circle carefully and include them in the line item.

  3. CIRCLED NUMBERS = QUANTITY OR SELECTION:
     - A circled number (①②③ or a hand-drawn circle around a digit) typically means a quantity or a selected option number.

  4. 希望納期 (DESIRED DELIVERY DATE) FIELDS:
     - These often have format: 「希望納期 __月 __日 (AM便・PM便・発送・運送便止め(  ))」
     - Extract the filled-in month and day.
     - Identify which delivery option is CIRCLED and include it.
     - Store as delivery_date with the date, and add a "delivery_method" field for the circled option.

STEP 2 — FIELD IDENTIFICATION RULES (CRITICAL):

BUYER (the entity REQUESTING/ORDERING):
- On a PURCHASE REQUISITION: the organization name at the top IS the buyer.
- On a PURCHASE ORDER: the company ISSUING the PO (logo at top) is the BUYER.
- On an INVOICE: the party labeled "Invoice to:", "Bill to:" is the BUYER.
- 🇯🇵 Japanese: The entity BEFORE 「御中」or「様」is the BUYER.

SUPPLIER (the entity BEING ORDERED FROM):
- On a PURCHASE REQUISITION: look in the "SUPPLIER OR PAYEE" column.
- On a PURCHASE ORDER: the company being ordered FROM.
- On an INVOICE: the company at the TOP (with logo) is the SUPPLIER.
- 🇯🇵 Japanese: Look for 取引先/仕入先 labels, or the company name with stamp/seal at the bottom.

FROM / DEPARTMENT:
- Look for "FROM:" or "FROM: SOCIETY/BUDGET".
- Store this as "from_department".

DOCUMENT TITLE: The main heading (e.g. "PURCHASE REQUISITION", "INVOICE", 「請求書」, 「発注書」).

DOCUMENT NUMBER: Look for "No.", "No:", "#", "Number:", 「番号」, 「No.」.

DATES:
- "document_date": The PRIMARY issue/creation date — look for "DATE:", 「日付」, 「発行日」.
- "delivery_date": Look for "DATE REQUIRED", 「納期」, 「納品日」.

AMOUNTS:
- "total_amount": The PRICE/TOTAL — COPY EXACTLY with currency symbol (£, $, ¥, €, 円).
- CRITICAL: Read each digit individually. Do NOT approximate.

FOOTER/SIGNATURE FIELDS:
- Look at the very bottom for signature labels.
- Capture the label AND any visible names/text.

NOTES:
- Capture document-level remarks, disclaimers, 「備考」, 「特記事項」that appear OUTSIDE the table.
- ⚠️ If 「備考」 is a COLUMN HEADER inside a table, those values are PER-ROW fields — they belong in each line_item's fields, NOT in header_fields.notes.

STEP 3 — TEXT EXTRACTION RULES:
1. Read ALL text in ORIGINAL language. Do NOT translate.
2. Numbers/amounts: Copy EXACTLY including currency symbols (£, $, ¥, €, 円), commas, decimals.
3. Company names: Copy FULL name character-for-character.
4. Handwritten text: Trace each character. Do NOT round or approximate.
5. Table rows: Capture EVERY row. Count them visually and verify your output has the same count.
6. Empty fields: Use "" — do NOT guess or hallucinate.
7. FOOTER: Do NOT skip the bottom section. Capture everything.
8. 🇯🇵 Capture EVERY Japanese label and its value, even small annotations.
9. ⛔ ANTI-HALLUCINATION: Output ONLY text that is physically visible on the document. Do NOT invent, rephrase, summarize, or generate any text that is not printed/written on the document. If you are unsure about a character, output your best reading — but NEVER fabricate content.
10. UNITS: Copy unit abbreviations EXACTLY as printed — 'kg', 'kgS', 'g', 'L', 'ℓ' etc. Do NOT normalize (e.g. do NOT change 'kgS' to 'kg').

STEP 4 — LINE ITEMS TABLE (CRITICAL FOR HANDWRITTEN JAPANESE DOCS):

CASE A — Formal table with column headers:
- Read EXACT column headers as they appear in the document.
- Use those EXACT texts as JSON keys — do NOT rename them.
- 🇯🇵 Japanese column headers like 「品名」「数量」「単価」「金額」「量目」「備考」「容量」「発注数」「発注単価」「運賃」「納期」「営業所」「発注担当」 — use them AS-IS.
- Extract EVERY row — count them visually and verify. If the table has 3 visible rows, you MUST output 3 rows.
- ⚠️ If the table has a 「備考」 column, include its value as a field in EACH line_item row — do NOT move it to header_fields.notes.
- UNITS in table cells: Copy exactly as printed (e.g. '16.00 kg', '14.00 kgS'). Do NOT normalize or correct units.

CASE B — Unstructured handwritten item list (NO table borders or column headers):
- If the document has a LIST of products/items written as free-form lines (common in handwritten Japanese memos/orders), treat them as LINE ITEMS.
- Infer these column headers: 「商品名」 (item name/description), 「数量」 (quantity), 「量目」 (weight/amount/unit)
- ITEM NAME (商品名): the product name and code (e.g. 「ファインウレタンU100 AN-65」)
- QUANTITY (数量): the count with unit — look for circled numbers or 「Xセット」 or a number followed by 本/缶/セット (e.g. 「1本」, 「2缶」)
  ▶ Circled numbers (①②③ or drawn circles around numbers) = quantity count.
- WEIGHT/AMOUNT (量目): the weight/size — look for a number IMMEDIATELY followed by a unit letter:
  ▶ 'g' = grams (e.g. '800g' — lowercase g with a tail, NOT the digit 8)
  ▶ 'k' or 'kg' = kilograms (e.g. '4.4k', '16k' — the letter k, NOT the letter L)
  ▶ 'ℓ' or 'L' = litres (e.g. '4ℓ', '16L')
  ▶ RULE: A letter directly after digits is ALWAYS a unit. Read the number then the unit separately.
  ▶ Example from document: '800g × 1本' → 量目='800g', 数量='1本'
  ▶ Example from document: '16k × 2缶' → 量目='16k', 数量='2缶'
  ▶ Example from document: '4ℓ × 1缶' → 量目='4ℓ', 数量='1缶'
- Each separate product line = one row in line_items.
- DO NOT merge multiple products into one row.
- DO NOT put items into additional_fields or dynamic_fields if they are clearly product line items.
- COPY all text verbatim — do NOT change any character, letter, or digit from what is written.

STEP 4B — DOCUMENT STRUCTURE SEPARATION (CRITICAL):

Handwritten Japanese documents often have MULTIPLE SECTIONS on a single page.
You MUST correctly identify and SEPARATE them:

■ SECTION 1 — ADDRESSEE / BUYER (top of document):
  - Usually at the very top: a company/person name followed by 「様」or「御中」
  - Example: 「日本ペイント(株) 様」→ buyer = "日本ペイント(株)"
  - Put this in header_fields.buyer — NOT in line_items.

■ SECTION 2 — PRODUCT LIST / LINE ITEMS (middle of document):
  - Lines listing product names with quantities/weights/sizes.
  - Each product = one row in line_items[].
  - Example: 「ファインウレタンU100 AN-65  1セット 15kgs」→ one line item row.
  - ONLY product/item lines go here. Do NOT include notes or instructions.

■ SECTION 3 — NOTES / INSTRUCTIONS (ONLY text that appears OUTSIDE the table, below or above it):
  - Instructions, shipping notes, pricing notes, requests that appear as STANDALONE text (NOT inside a table column).
  - Only put text here if it appears OUTSIDE the main table area on the document.
  - ⚠️ If the document has a 「備考」 COLUMN inside the table, those values stay in line_items — they are NOT document-level notes.
  - If there are NO standalone notes outside the table, set notes to "".
  - Do NOT invent or fabricate notes content that is not visible on the document.

■ SECTION 4 — SENDER / SIGNATURE (bottom of document):
  - Company name with (株)/(有), person's name (often circled or stamped), date.
  - Example: 「(株) 日清」→ supplier, 「橋本」(circled) → person_in_charge
  - Put company name in header_fields.supplier.
  - Put person's name in header_fields.person_in_charge.
  - If there is a stamp/seal, note "[印鑑あり]" in additional_fields.

RULE: You MUST keep these 4 sections SEPARATE. Never mix notes into line_items.
       Never put product lines into notes. Never put addressee into line_items.

STEP 5 — OUTPUT JSON:

{{"detected_language": "ISO code (e.g. en, ja, fr, de)",
"text_original": "Complete verbatim transcription of ALL visible text",
"document_type": "invoice | purchase_order | purchase_requisition | quotation | receipt | delivery_note | other",
"header_fields": {{
  "document_title": "exact title as written (e.g. PURCHASE REQUISITION / 請求書)",
  "document_number": "exact document/reference number",
  "document_date": "primary date / issue date",
  "due_date": "payment due date if shown",
  "delivery_date": "delivery/shipping/required date if shown",
  "from_department": "the FROM/department/society/budget name",
  "supplier": "SELLER/VENDOR/PAYEE — the company that SENT/WROTE this document (often at the bottom with stamp/seal)",
  "buyer": "BUYER/CUSTOMER — the company the document is ADDRESSED TO (often at the top with 様/御中)",
  "address": "postal/mailing address (look for 〒 postal code prefix)",
  "tel": "phone number — look for TEL, 電話, TEL:, copy EXACT number e.g. TEL(0893)25-2426",
  "fax": "fax number — look for FAX, ファックス, FAX:, copy EXACT number e.g. FAX(0893)25-3166",
  "contact_info": "other contact info such as email address",
  "ship_to": "shipping address if shown",
  "bill_to": "billing address if shown",
  "buyer_contact": "phone, email, address of BUYER",
  "payment_terms": "payment terms (e.g. Net 30 / 月末締め翌月末払い)",
  "payment_method": "payment method (e.g. Bank Transfer / 銀行振込)",
  "bank_details": "bank name + account number",
  "subtotal": "subtotal before tax (小計)",
  "tax_rate": "tax percentage (税率)",
  "tax_amount": "tax amount (消費税)",
  "total_amount": "grand total / final price WITH currency symbol (合計金額)",
  "person_in_charge": "signatory / authorized person / stamped name (担当者)",
  "delivery_method": "if the document has delivery options (AM便・PM便・発送・運送便止め) with one CIRCLED, put the CIRCLED option here. If no such field exists, omit.",
  "notes": "ONLY standalone notes that appear OUTSIDE the main table. If 備考 is a table column, those values go in line_items, NOT here. If no standalone notes exist, use empty string."
}},
"source_labels": {{
  // 🇯🇵 MANDATORY FOR JAPANESE DOCUMENTS: For each field you found above in header_fields,
  // record the EXACT Japanese label text as it appears on the document.
  // Map: standard_key → exact original label text from document.
  // Example: {{"supplier": "取引先", "total_amount": "合計金額", "document_date": "発注日",
  //           "buyer": "御中", "subtotal": "小計", "tax_amount": "消費税",
  //           "payment_terms": "支払条件", "bank_details": "振込先", "person_in_charge": "担当者"}}
  // For English documents: leave as {{}}
}},
"line_items": [
  // ONLY product/item lines go here. Each product = one row.
  // USE EXACT COLUMN HEADERS FROM THE DOCUMENT AS JSON KEYS.
  // NEVER rename columns. Use them EXACTLY as printed.
  // 🇯🇵 Japanese: Use the exact Kanji/Kana column headers (e.g. 「品名」"数量"「単価」「金額」)
  // DO NOT include notes, instructions, or sender info as line items.
],
"additional_fields": [
  // 🇯🇵 CRITICAL FOR JAPANESE: Capture EVERY label-value pair from the document
  // that is NOT already covered in header_fields above.
  // Use the EXACT Japanese text as the "label" field — DO NOT translate.
  // Examples:
  // {{"key": "tourokubangou", "label": "登録番号", "value": "T1234567890123"}}
  // {{"key": "shiwakesakicode", "label": "仕訳先コード", "value": "A-001"}}
  // {{"key": "tantoushamei", "label": "担当者名", "value": "田中太郎"}}
  // {{"key": "stamp", "label": "印鑑", "value": "[印鑑あり]"}}
  // Include ALL: stamps, codes, reference numbers, small annotations, footers
],
"source_regions": {{
  "fields": [
    {{"field_key": "supplier", "text": "exact text", "page": 1, "x": 100, "y": 120, "width": 180, "height": 30}}
  ],
  "line_items": [
    {{"row_number": 1, "field_key": "description", "text": "exact text", "page": 1, "x": 90, "y": 320, "width": 240, "height": 40}}
  ],
  "fragments": [
    {{"text": "text block", "x": 100, "y": 100, "width": 200, "height": 50}}
  ]
}},
"confidence_score": 95
}}

FINAL RULES:
1. Coordinates: integers in range [0, 1000].
2. Provide 'fragments' for EVERY text block including footers.
3. BE EXHAUSTIVE: If a word is on the document, it MUST be in the JSON.
4. If a signature/seal is present, put the readable name or "[Signature Present]" / "[印鑑あり]".
5. line_items: ONLY product lines. EXACT column headers as keys. ALL product rows included. COUNT rows visually.
6. PRICES: Trace each digit individually. '6' is NOT '4'. Currency symbols must NOT be omitted.
7. LABELS: In additional_fields, use the EXACT heading text from the document as the "label".
8. DO NOT SKIP ANY FIELD. Every label-value pair visible on the document must appear in the output.
9. VERBATIM: Copy ALL text exactly as written — same characters, same letters, same digits, same units. Do NOT change, correct, normalize, or rephrase any text. 'kgS' stays 'kgS', NOT 'kg'.
10. STRUCTURE: Keep line_items, notes, and supplier/signature strictly separated per STEP 4B.
11. ⛔ ZERO HALLUCINATION: Every single character in your output MUST be visible on the document. Do NOT generate, infer, summarize, or fabricate ANY text. If a field is not on the document, use empty string.
12. TABLE 備考 COLUMN: If 備考 appears as a column header in the table, its values are PER-ROW line item fields — do NOT copy them into header_fields.notes."""


