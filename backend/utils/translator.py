"""
Production-grade translator for Japanese→English business documents.

Key improvements:
1. Domain glossary integration for consistent product/company name translation
2. No table content truncation (handles full line-item lists)
3. Structured translation — translates each field precisely
4. Post-processing with glossary corrections
5. Works on ALL file types (including scanned PDFs which are now OCR'd in Japanese)
"""

import json
from groq import Groq
from config import settings
from utils.json_extractor import extract_json_from_response
from utils.glossary import (
    build_glossary_prompt_section,
    apply_glossary_to_text,
    apply_glossary_to_dict,
)


def get_groq_client():
    if settings.GROQ_API_KEY:
        return Groq(api_key=settings.GROQ_API_KEY)
    return None


async def translate_to_english(parsed_content: dict) -> dict:
    """
    Translate parsed content from Japanese to English.
    
    Now handles ALL document types including scanned PDFs 
    (which were previously skipped because Vision did inline translation).
    """
    client = get_groq_client()
    if not client:
        metadata = parsed_content.get("metadata", {}) or {}
        metadata["translation_error"] = "GROQ_API_KEY missing"
        parsed_content["metadata"] = metadata
        return parsed_content

    text = parsed_content.get("text", "") or ""
    tables = parsed_content.get("tables", []) or []
    metadata = parsed_content.get("metadata", {}) or {}

    # Check if content is already in English
    if metadata.get("is_already_english"):
        return parsed_content

    # Build content to translate — NO truncation for tables
    content_parts = []
    if text:
        content_parts.append(f"TEXT:\n{text}")
    if tables:
        # Send full table data — no 3000 char truncation
        tables_json = json.dumps(tables, ensure_ascii=False, indent=2)
        content_parts.append(f"TABLES/LINE ITEMS:\n{tables_json}")

    # Also translate extracted_json header fields if present
    extracted_json = metadata.get("extracted_json", {})
    if extracted_json:
        header_fields = extracted_json.get("header_fields", {})
        if header_fields:
            content_parts.append(f"HEADER FIELDS:\n{json.dumps(header_fields, ensure_ascii=False, indent=2)}")
        additional = extracted_json.get("additional_fields", [])
        if additional:
            content_parts.append(f"ADDITIONAL FIELDS:\n{json.dumps(additional, ensure_ascii=False, indent=2)}")

    content_to_translate = "\n\n".join(content_parts)

    if not content_to_translate.strip():
        return parsed_content

    # Preserve original text and tables BEFORE translation
    metadata["text_original"] = text
    if tables:
        metadata["tables_original"] = tables

    # Translation with retry
    for attempt in range(3):
        is_retry = attempt > 0
        result = await _do_translate(client, content_to_translate, is_retry)

        if result is None:
            continue

        t_conf = result.get("translation_confidence", 70)
        if isinstance(t_conf, float) and t_conf <= 1.0:
            t_conf = int(t_conf * 100)
        t_conf = max(1, min(100, int(t_conf)))

        # Apply glossary corrections to all translated text
        text_en = apply_glossary_to_text(result.get("text_en", text))
        tables_en = result.get("tables_en")
        if tables_en and isinstance(tables_en, list):
            tables_en = [
                apply_glossary_to_dict(item) if isinstance(item, dict) else item
                for item in tables_en
            ]
        header_en = result.get("header_fields_en", {})
        if header_en:
            header_en = apply_glossary_to_dict(header_en)
        additional_en = result.get("additional_fields_en", [])
        if additional_en:
            additional_en = [apply_glossary_to_dict(f) if isinstance(f, dict) else f for f in additional_en]

        # Update parsed content
        parsed_content["text"] = text_en
        if tables_en:
            parsed_content["tables"] = tables_en

        metadata["original_language"] = result.get("original_language", "ja")
        metadata["is_already_english"] = result.get("is_already_english", False)
        metadata["translation_confidence"] = t_conf

        # Store translated header/additional fields back into extracted_json
        if header_en and extracted_json:
            extracted_json["header_fields_en"] = header_en
        if additional_en and extracted_json:
            extracted_json["additional_fields_en"] = additional_en
        metadata["extracted_json"] = extracted_json

        parsed_content["metadata"] = metadata
        parsed_content["language"] = "en"

        print(f"  ✅ Translation: confidence {t_conf}% (attempt {attempt + 1})")
        return parsed_content

    # If all retries failed, return with original text
    parsed_content["metadata"] = metadata
    return parsed_content


async def _do_translate(client, content: str, is_retry: bool) -> dict | None:
    """Execute a single translation attempt."""
    retry_note = ""
    if is_retry:
        retry_note = "IMPORTANT: Previous translation had issues. Be MORE precise. Translate EVERY word."

    glossary = build_glossary_prompt_section()

    prompt = f"""You are a world-class Japanese→English translator for business documents (paint/coating industry).
{retry_note}

{glossary}

TRANSLATION RULES:
1. Translate EVERY word/character to English. Leave NOTHING in Japanese.
2. Company names: Use the glossary above. If not in glossary, transliterate (e.g. スガタ商事 → Sugata Trading).
3. Product names: Use glossary if available. Otherwise transliterate katakana (do NOT literally translate).
4. Keep model numbers, codes, dates, phone/fax numbers EXACTLY as written.
5. Technical terms: Use industry-standard English (primer, sealer, filler, top coat, etc.)
6. Size notation: "15K" → "15kg", "kgS" → "kg set"
7. Translate table/line item data row by row — do NOT skip any rows.
8. If content is already in English, return it unchanged with is_already_english=true.

RETURN ONLY A SINGLE RAW JSON OBJECT. No markdown. No code blocks.

{{"text_en": "Complete English translation of the text section",
"tables_en": [translated table/line item rows preserving structure],
"header_fields_en": {{translated header fields}},
"additional_fields_en": [translated additional fields],
"original_language": "ja",
"is_already_english": false,
"translation_confidence": 90}}

CONTENT TO TRANSLATE:
{content}"""

    try:
        response = client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.02 if is_retry else 0.05,
            max_completion_tokens=4096,
        )

        raw = response.choices[0].message.content
        return extract_json_from_response(raw)

    except Exception as e:
        print(f"  ❌ Translation error: {str(e)}")
        return None
