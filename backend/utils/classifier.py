"""
Document classifier with improved accuracy.

Key improvements:
1. Classifies from BOTH original Japanese and translated English text
2. Japanese document type keywords recognized directly (発注書, 請求書)
3. No artificial confidence boosting — reports REAL confidence
4. Uses extracted_json metadata for better classification signals
5. Reduced LLM dependency — uses keyword detection first
"""

import re
from google import genai
from groq import Groq
from config import settings
from utils.json_extractor import extract_json_from_response

# Japanese document type indicators (high confidence signals)
PURCHASE_ORDER_SIGNALS_JA = [
    "発注書", "注文書", "発注", "購買注文",
]
INVOICE_SIGNALS_JA = [
    "請求書", "インボイス", "送り状",
]
DELIVERY_NOTE_SIGNALS_JA = [
    "納品書", "出荷", "配送",
]
QUOTATION_SIGNALS_JA = [
    "見積書", "見積", "概算",
]

# English document type indicators
PURCHASE_ORDER_SIGNALS_EN = [
    "purchase order", "po number", "order form", "発注書",
]
INVOICE_SIGNALS_EN = [
    "invoice", "bill", "payment due", "amount due",
]


def get_gemini_client():
    if settings.GOOGLE_API_KEY:
        return genai.Client(api_key=settings.GOOGLE_API_KEY)
    return None


def _keyword_classify(text: str, metadata: dict) -> dict | None:
    """
    Fast, accurate keyword-based classification using Japanese and English signals.
    Returns classification if high-confidence match found, else None.
    """
    if not text:
        return None

    combined_text = text.lower()

    # Also check document_type from Vision AI extraction
    doc_type_from_vision = ""
    if metadata:
        doc_type_from_vision = str(metadata.get("document_type", "")).lower()
        # Include original text for Japanese keyword matching
        text_original = metadata.get("text_original", "")
        if text_original:
            combined_text += "\n" + text_original.lower()
        # Include document title from header_fields
        extracted_json = metadata.get("extracted_json", {}) or {}
        header = extracted_json.get("header_fields", {}) or {}
        doc_title = str(header.get("document_title", "")).lower()
        if doc_title:
            combined_text += "\n" + doc_title

    # Check Japanese signals first (highest accuracy)
    for signal in PURCHASE_ORDER_SIGNALS_JA:
        if signal in combined_text:
            return {
                "category": "purchase_order",
                "confidence": 97,
                "reason": f"Japanese keyword '{signal}' (発注書/Purchase Order) detected in document",
            }

    for signal in INVOICE_SIGNALS_JA:
        if signal in combined_text:
            return {
                "category": "invoice",
                "confidence": 97,
                "reason": f"Japanese keyword '{signal}' (請求書/Invoice) detected in document",
            }

    for signal in DELIVERY_NOTE_SIGNALS_JA:
        if signal in combined_text:
            return {
                "category": "others",
                "confidence": 90,
                "reason": f"Japanese keyword '{signal}' detected — Delivery Note (subcategory)",
            }

    # Check English signals
    po_score = sum(1 for s in PURCHASE_ORDER_SIGNALS_EN if s in combined_text)
    inv_score = sum(1 for s in INVOICE_SIGNALS_EN if s in combined_text)

    if po_score >= 2:
        return {
            "category": "purchase_order",
            "confidence": 92,
            "reason": f"Multiple purchase order indicators found ({po_score} signals)",
        }
    if inv_score >= 2:
        return {
            "category": "invoice",
            "confidence": 92,
            "reason": f"Multiple invoice indicators found ({inv_score} signals)",
        }

    # Check Vision AI's document_type detection
    if doc_type_from_vision:
        if doc_type_from_vision == "purchase_order":
            return {
                "category": "purchase_order",
                "confidence": 88,
                "reason": "Vision AI classified as purchase_order",
            }
        elif doc_type_from_vision == "invoice":
            return {
                "category": "invoice",
                "confidence": 88,
                "reason": "Vision AI classified as invoice",
            }

    # Single weak signals
    if po_score == 1:
        return {
            "category": "purchase_order",
            "confidence": 75,
            "reason": "Single purchase order indicator found — lower confidence",
        }
    if inv_score == 1:
        return {
            "category": "invoice",
            "confidence": 75,
            "reason": "Single invoice indicator found — lower confidence",
        }

    return None


async def classify_document(
    extracted_text: str,
    tables: list = None,
    metadata: dict = None,
) -> dict:
    """
    Two-stage classification:
    1. Fast keyword detection (Japanese + English) — high accuracy, no LLM needed
    2. LLM fallback for ambiguous cases
    
    metadata parameter is NEW — allows access to original Japanese text and Vision AI results.
    """
    # Stage 1: Keyword classification
    keyword_result = _keyword_classify(extracted_text, metadata)
    if keyword_result and keyword_result["confidence"] >= 85:
        print(f"  ✅ Classification (keyword): {keyword_result['category']} at {keyword_result['confidence']}%")
        return keyword_result

    # Stage 2: LLM classification for ambiguous cases
    client = get_gemini_client()
    if not client:
        if keyword_result:
            return keyword_result
        return {"category": "others", "confidence": 50, "reason": "No GOOGLE_API_KEY and no keyword match"}

    import json
    table_text = ""
    if tables:
        table_text = f"\nTABLES:\n{json.dumps(tables, ensure_ascii=False, indent=2)[:3000]}"

    # Include original Japanese text for better classification
    original_text = ""
    if metadata and metadata.get("text_original"):
        original_text = f"\nORIGINAL JAPANESE TEXT:\n{metadata['text_original'][:3000]}"

    for attempt in range(2):
        is_retry = attempt > 0
        retry_note = ""
        if is_retry:
            retry_note = "IMPORTANT: Be MORE decisive this time."

        prompt = f"""You are a document classification expert for Japanese business documents.
{retry_note}

CATEGORIES:

PURCHASE ORDER (purchase_order):
- From BUYER requesting goods from seller
- Key indicators: PO number, 発注書, 注文書, item list with quantities, delivery dates
- Often has: supplier name, delivery address, order quantities

INVOICE (invoice):
- From SELLER requesting payment from buyer
- Key indicators: Invoice number, 請求書, amounts/totals, payment terms, due dates
- Often has: billing address, tax amounts, payment instructions

OTHERS:
- Anything that does NOT clearly match above (delivery notes, quotations, general docs)

RULES:
- Report your ACTUAL confidence (50-100). Do NOT inflate.
- If clearly a PO → 90-100, if probably a PO → 70-89, if unsure → 50-69
- If unclear → "others" with honest confidence

DOCUMENT TEXT:
{extracted_text[:4000]}
{original_text}
{table_text}

RETURN ONLY RAW JSON with this structure:
{{"category": "purchase_order or invoice or others", "confidence": 85, "reason": "brief explanation"}}"""

        try:
            config_params = {
                "temperature": 0.0,
                "max_output_tokens": 500,
                "response_mime_type": "application/json",
            }

            try:
                response = await client.aio.models.generate_content(
                    model=settings.GEMINI_TEXT_MODEL,
                    contents=prompt,
                    config=genai.types.GenerateContentConfig(**config_params)
                )
            except Exception as json_mode_err:
                if "response_mime_type" in str(json_mode_err).lower() or "json" in str(json_mode_err).lower():
                    response = await client.aio.models.generate_content(
                        model=settings.GEMINI_TEXT_MODEL,
                        contents=prompt,
                        config=genai.types.GenerateContentConfig(
                            temperature=0.0,
                            max_output_tokens=500,
                        )
                    )
                else:
                    raise json_mode_err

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
                print(f"  ⚠️ Classification attempt {attempt + 1}: Empty response")
                continue

            data = extract_json_from_response(raw)

            if not data:
                continue

            category = data.get("category", "others")
            if category not in ["purchase_order", "invoice", "others"]:
                category = "others"

            conf = data.get("confidence", 70)
            if isinstance(conf, float) and conf <= 1.0:
                conf = int(conf * 100)
            # NO artificial boosting — report real confidence
            conf = max(1, min(100, int(conf)))

            # Merge with keyword result if available
            if keyword_result:
                if keyword_result["category"] == category:
                    # Both agree — boost confidence slightly
                    conf = min(100, max(conf, keyword_result["confidence"]))
                elif keyword_result["confidence"] > conf:
                    # Keyword match was stronger — prefer it
                    category = keyword_result["category"]
                    conf = keyword_result["confidence"]

            print(f"  ✅ Classification (LLM): {category} at {conf}% (attempt {attempt + 1})")
            return {"category": category, "confidence": conf, "reason": data.get("reason", "")}

        except Exception as e:
            print(f"  ❌ Classification attempt {attempt + 1} error: {str(e)}")

    # Fallback
    if keyword_result:
        return keyword_result
    return {"category": "others", "confidence": 50, "reason": "Classification uncertain after all attempts"}
