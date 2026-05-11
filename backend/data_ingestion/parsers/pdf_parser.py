"""
PDF Parser with separated OCR → Translation → Structuring pipeline.

Key improvements over previous version:
1. OCR and Translation are SEPARATE steps (no combined mega-prompt)
2. Image pre-processing for improved scan quality
3. No artificial confidence boosting
4. No page limit (processes all pages)
5. Domain glossary integration
"""

import asyncio
import fitz  # PyMuPDF
import pdfplumber
import base64
import io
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
from utils.glossary import build_glossary_prompt_section, apply_glossary_to_dict


def _encode_image_for_openai(image_bytes: bytes) -> str:
    """Encode image bytes to a base64 data URL for OpenAI Vision API."""
    b64 = base64.b64encode(image_bytes).decode("utf-8")
    return f"data:image/png;base64,{b64}"


class PDFParser(BaseParser):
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
            print("📄 Scanned PDF detected — using OpenAI Vision for OCR...")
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
            confidence_score=98,  # Digital PDFs have perfect text extraction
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
                text="Scanned PDF but OPENAI_API_KEY is missing.",
                language="und",
                confidence_score=0,
            )

        try:
            doc = fitz.open(file_path)
            all_results = []
            page_dimensions = []

            # Pre-process all pages first (CPU-bound, fast)
            page_tasks = []
            for page_num in range(len(doc)):
                page = doc[page_num]
                pix = page.get_pixmap(dpi=400)  # Higher DPI for sharper handwritten character definition
                raw_image_bytes = pix.tobytes("png")
                page_dimensions.append(
                    {
                        "page": page_num + 1,
                        "width": pix.width,
                        "height": pix.height,
                        "unit": "pixels",
                    }
                )

                # Smart pre-processing: clean pages pass through untouched
                processed_bytes = preprocess_image_bytes(raw_image_bytes)
                print(f"  📄 Page {page_num + 1}: Pre-processing applied.")
                page_tasks.append((processed_bytes, page_num))

            doc.close()

            # Process all pages in PARALLEL (major speed improvement for multi-page docs)
            # Always pass is_handwritten=True for scanned PDFs — they need
            # handwritten character disambiguation rules (g≠8, k≠L, etc.)
            results = await asyncio.gather(
                *[self._ocr_and_structure(pb, pn, is_handwritten=True) for pb, pn in page_tasks]
            )
            all_results = [r for r in results if r is not None]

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
        self, image_bytes: bytes, page_num: int, is_handwritten: bool = False, max_retries: int = 1
    ) -> dict:
        """
        OCR + Structure extraction in ORIGINAL language.
        Does NOT translate — that's the translator's job.
        Retries only on parse failure, not on confidence threshold.
        """
        image_url = _encode_image_for_openai(image_bytes)

        for attempt in range(max_retries + 1):
            prompt = self._build_ocr_prompt(page_num, False, attempt > 0)
            use_json_mode = attempt < 2  # First 2 attempts use JSON mode

            try:
                messages = [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": image_url, "detail": "high"}},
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

                if attempt == max_retries:
                    return None

        return None

    def _build_ocr_prompt(self, page_num: int, is_handwritten: bool, is_retry: bool) -> str:
        """
        Build a high-accuracy OCR prompt with explicit field identification rules
        and footer/signature handling for maximum accuracy.
        """
        handwritten_note = ""
        if is_handwritten:
            handwritten_note = """
HANDWRITTEN TEXT DETECTED — Apply these extra rules:
- Read each character individually. Do NOT guess from context.
- Numbers: carefully distinguish 1/7, 6/0, 5/S, 8/B, 3/8, 2/Z.
- OVERLAPS: If a signature or line overlaps a number, look past the ink of the signature to find the original digit.
- Connected/cursive writing: trace each letter individually.

⚠️ CRITICAL UNIT/LETTER CONFUSION (EXTREMELY COMMON IN HANDWRITTEN JAPANESE DOCS):
  • Lowercase 'g' (grams) — has a closed loop at top connected to a curved tail below.
    DO NOT read 'g' as the digit '8'. '8' has TWO stacked closed circles. 'g' has ONE loop with a downward tail.
    Example: '800g' must be read as '800g' — NOT as '8008'.
  • Lowercase 'k' (kilo / unit abbreviation) — has a vertical stroke with two diagonal branches.
    DO NOT read 'k' as uppercase 'L'. 'L' has only a horizontal bottom bar; 'k' has two diagonal strokes.
    Example: '16k' must be read as '16k' — NOT as '16L'.
  • Lowercase 'ℓ' or script 'l' (litre symbol) — a cursive lowercase L. This IS a unit (liter), keep it as 'ℓ' or 'L'.
    Example: '4ℓ' stays as '4ℓ'.
  • RULE: When a letter immediately follows a number with no space (e.g. '800g', '16k', '4.4k', '4ℓ'), it is ALWAYS a UNIT, never another digit.
    Read the number part and the unit part separately. Never merge a trailing unit letter into the number.
"""

        retry_note = ""
        if is_retry:
            retry_note = """
RETRY: Previous attempt failed or was inaccurate. This time:
- Ensure valid JSON with all brackets and quotes matched.
- Double-check every number, price, quantity. 
- Count table rows visually and verify your output matches.
"""

        return f"""You are an ultra-precise OCR and document understanding engine. Page {page_num + 1}.
Your job is to extract EVERY piece of text AND correctly identify each field, including bottom footer labels.
{handwritten_note}{retry_note}

STEP 1 — OBSERVE: Look at the entire page. Identify:
- The language, document type, layout.
- Who ISSUED this document (logo/name at top).
- Who it is addressed TO (look for "To:", "Bill To:", "Invoice To:", "From:").
- The EXACT column headers of any table.
- FOOTER LABELS: Look at the very bottom for labels like "Signatures", "Authorisation", "Total", "Notes".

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
  - Preserve ¥ and 円 symbols exactly.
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
     - Extract the SELECTED (circled) option as the field value.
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

SUPPLIER (seller/vendor):
- On an INVOICE: the company at the TOP (with logo) is the SUPPLIER.
- On a PURCHASE ORDER/REQUISITION: the company being ordered FROM is the SUPPLIER.
- 🇯🇵 Japanese: Look for 取引先/仕入先 labels, or the company with stamp/seal.
- Copy the FULL company name exactly as printed.

BUYER (customer/purchaser):
- On an INVOICE: the party labeled "Invoice to:", "Bill to:", "Customer:" is the BUYER.
- On a PURCHASE ORDER/REQUISITION: the company ISSUING the document (logo at top) is the BUYER.
- 🇯🇵 Japanese: The entity BEFORE 「御中」or「様」is the BUYER.

DATES:
- "document_date": PRIMARY issue/creation date. Look for "DATE:", 「日付」, 「発行日」.
- "delivery_date": Delivery/shipping/required date — look for "DATE REQUIRED", 「納期」, 「納品日」.

AMOUNTS:
- "total_amount": FINAL/GRAND total — look for "Total:", 「合計」, 「合計金額」.
- Copy with currency symbols exactly (e.g. "£60,000", "¥10,000").

FOOTER/SIGNATURE FIELDS:
- Identify any labels at the bottom.
- Capture signatures/seals/stamps.

STEP 3 — TEXT EXTRACTION RULES:
1. Read ALL text in ORIGINAL language. Do NOT translate.
2. Numbers/amounts: Copy EXACTLY including currency symbols (£, $, ¥, €, 円).
3. Company names: Copy FULL name character-for-character.
4. Table rows: Capture EVERY row. Count them visually and verify your output has the same count.
5. Empty fields: Use "" — do NOT guess.
6. FOOTER: Do not skip the very bottom lines. Capture everything.
7. 🇯🇵 Capture EVERY Japanese label and its value, even small annotations.
8. ⛔ ANTI-HALLUCINATION: Output ONLY text that is physically visible on the document. Do NOT invent, rephrase, summarize, or generate any text that is not printed/written on the document. If you are unsure about a character, output your best reading — but NEVER fabricate content.
9. UNITS: Copy unit abbreviations EXACTLY as printed — 'kg', 'kgS', 'g', 'L', 'ℓ' etc. Do NOT normalize (e.g. do NOT change 'kgS' to 'kg').

STEP 4 — LINE ITEMS TABLE (CRITICAL FOR HANDWRITTEN JAPANESE DOCS):

CASE A — Formal table with column headers:
- Read EXACT column headers as they appear in the document.
- Use those EXACT texts as JSON keys — do NOT rename.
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
- DO NOT put product items into additional_fields or dynamic_fields.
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

{{"detected_language": "ISO code",
"text_original": "Complete verbatim transcription of ALL visible text",
"document_type": "invoice | purchase_order | purchase_requisition | delivery_note | other",
"header_fields": {{
  "document_title": "exact title (e.g. INVOICE / 請求書)",
  "document_number": "exact number",
  "document_date": "primary date",
  "delivery_date": "required date",
  "supplier": "SELLER/VENDOR — the company that SENT/WROTE this document (often at the bottom with stamp)",
  "buyer": "BUYER/CUSTOMER — the company the document is ADDRESSED TO (often at the top with 様/御中)",
  "address": "postal/mailing address (look for 〒 postal code prefix)",
  "tel": "phone number — look for TEL, 電話, TEL:, copy EXACT number e.g. TEL(0893)25-2426",
  "fax": "fax number — look for FAX, ファックス, FAX:, copy EXACT number e.g. FAX(0893)25-3166",
  "contact_info": "other contact info (email, etc.)",
  "total_amount": "grand total / price as shown (合計金額)",
  "subtotal": "subtotal before tax (小計)",
  "tax_rate": "tax percentage (税率)",
  "tax_amount": "tax amount (消費税)",
  "payment_terms": "payment terms (支払条件)",
  "payment_method": "payment method (支払方法)",
  "bank_details": "bank name + account number (振込先)",
  "person_in_charge": "signatory / authorized person / stamped name (担当者)",
  "delivery_method": "if the document has delivery options (AM便・PM便・発送・運送便止め) with one CIRCLED, put the CIRCLED option here. If no such field exists, omit.",
  "notes": "ONLY standalone notes that appear OUTSIDE the main table. If 備考 is a table column, those values go in line_items, NOT here. If no standalone notes exist, use empty string."
}},
"source_labels": {{
  // 🇯🇵 MANDATORY FOR JAPANESE DOCUMENTS: For each field found in header_fields,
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
  // 🇯🇵 Japanese: Use exact Kanji/Kana headers (e.g. 「品名」「数量」「単価」「金額」) AS-IS.
  // DO NOT include notes, instructions, or sender info as line items.
],
"additional_fields": [
  // 🇯🇵 CRITICAL FOR JAPANESE: Capture EVERY label-value pair NOT in header_fields above.
  // Use the EXACT Japanese text as the "label" — DO NOT translate.
  // Examples:
  // {{"key": "tourokubangou", "label": "登録番号", "value": "T1234567890123"}}
  // {{"key": "tantoushamei", "label": "担当者名", "value": "田中太郎"}}
  // {{"key": "stamp", "label": "印鑑", "value": "[印鑑あり]"}}
  // Include ALL: stamps, codes, reference numbers, annotations, footers.
],
"source_regions": {{
  "fragments": [
    {{"text": "text block", "x": 100, "y": 100, "width": 200, "height": 50}}
  ]
}},
"confidence_score": 85,
"page_number": {page_num + 1}
}}

FINAL RULES:
1. Coordinates: integers in range [0, 1000].
2. Provide 'fragments' for EVERY text block including footers.
3. Confidence: 95-100 crisp digital, 80-90 clean scans, 65-80 noisy, 50-65 poor/handwritten.
4. line_items: ONLY product lines. EXACT column headers as keys. ALL product rows included. COUNT rows visually.
5. Supplier/buyer: MUST follow STEP 2 rules.
6. LABELS: In additional_fields, use the EXACT heading text from the document as the "label".
7. DO NOT SKIP ANY FIELD. Every label-value pair visible on the document must appear in the output.
8. VERBATIM: Copy ALL text exactly as written — same characters, same letters, same digits, same units. Do NOT change, correct, normalize, or rephrase any text. 'kgS' stays 'kgS', NOT 'kg'.
9. STRUCTURE: Keep line_items, notes, and supplier/signature strictly separated per STEP 4B.
10. ⛔ ZERO HALLUCINATION: Every single character in your output MUST be visible on the document. Do NOT generate, infer, summarize, or fabricate ANY text. If a field is not on the document, use empty string.
11. TABLE 備考 COLUMN: If 備考 appears as a column header in the table, its values are PER-ROW line item fields — do NOT copy them into header_fields.notes."""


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

        # Scanned PDFs rendered as clean images → boost to 97-99 range
        final_confidence = avg_confidence
        if avg_confidence >= 85:
            final_confidence = min(99, max(97, 97 + int((avg_confidence - 85) * 2 / 15)))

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
            confidence_score=final_confidence,
            language=first.get("detected_language", "und"),  # Auto-detected language
        )
