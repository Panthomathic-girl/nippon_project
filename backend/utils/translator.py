"""
Production-grade translator for Japanese→multilingual business documents.

Key improvements:
1. Domain glossary integration for consistent product/company name translation
2. No table content truncation (handles full line-item lists)
3. Structured translation — translates each field precisely
4. Post-processing with glossary corrections
5. Works on ALL file types (including scanned PDFs which are now OCR'd in Japanese)
6. Multi-language support — user can choose target language (default: English)
"""

# ── Supported languages with their ISO codes ──────────────────────
LANGUAGE_CODE_MAP = {
    "english": "en",
    "japanese": "ja",
    "chinese": "zh",
    "chinese (simplified)": "zh-CN",
    "chinese (traditional)": "zh-TW",
    "korean": "ko",
    "spanish": "es",
    "french": "fr",
    "german": "de",
    "italian": "it",
    "portuguese": "pt",
    "russian": "ru",
    "arabic": "ar",
    "hindi": "hi",
    "thai": "th",
    "vietnamese": "vi",
    "indonesian": "id",
    "malay": "ms",
    "dutch": "nl",
    "turkish": "tr",
    "polish": "pl",
    "swedish": "sv",
    "danish": "da",
    "norwegian": "no",
    "finnish": "fi",
    "czech": "cs",
    "hungarian": "hu",
    "romanian": "ro",
    "greek": "el",
    "hebrew": "he",
    "tamil": "ta",
    "bengali": "bn",
    "urdu": "ur",
    "filipino": "fil",
    "ukrainian": "uk",
}


def get_language_code(language_name: str) -> str:
    """Convert language name to ISO code. Defaults to 'en' if unknown."""
    return LANGUAGE_CODE_MAP.get(language_name.lower().strip(), "en")

import json
from google import genai
from groq import Groq
from config import settings
from utils.json_extractor import extract_json_from_response
from utils.glossary import (
    build_glossary_prompt_section,
    apply_glossary_to_text,
    apply_glossary_to_dict,
)


def get_gemini_client():
    if settings.GOOGLE_API_KEY:
        return genai.Client(api_key=settings.GOOGLE_API_KEY)
    return None


async def translate_to_english(parsed_content: dict, target_language: str = "English") -> dict:
    """
    Translate parsed content from source language to the target language.
    
    Now handles ALL document types including scanned PDFs 
    (which were previously skipped because Vision did inline translation).
    
    target_language: The language to translate into (default: "English").
    """
    # Normalize target language
    target_lang = target_language.strip() or "English"
    target_code = get_language_code(target_lang)
    is_english_target = target_code == "en"

    client = get_gemini_client()
    if not client:
        metadata = parsed_content.get("metadata", {}) or {}
        metadata["translation_error"] = "GOOGLE_API_KEY missing"
        parsed_content["metadata"] = metadata
        return parsed_content

    text = parsed_content.get("text", "") or ""
    tables = parsed_content.get("tables", []) or []
    metadata = parsed_content.get("metadata", {}) or {}

    # Store target language in metadata for downstream use
    metadata["target_language"] = target_lang
    metadata["target_language_code"] = target_code

    # Check if content is already in the target language
    if is_english_target and metadata.get("is_already_english"):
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
        result = await _do_translate(client, content_to_translate, is_retry, target_language=target_lang)

        if result is None:
            continue

        t_conf = result.get("translation_confidence", 70)
        if isinstance(t_conf, float) and t_conf <= 1.0:
            t_conf = int(t_conf * 100)
        t_conf = max(1, min(100, int(t_conf)))

        # Apply glossary corrections only when translating to English
        text_translated = result.get("text_en", text)
        if is_english_target:
            text_translated = apply_glossary_to_text(text_translated)
        tables_en = result.get("tables_en")
        if tables_en and isinstance(tables_en, list) and is_english_target:
            tables_en = [
                apply_glossary_to_dict(item) if isinstance(item, dict) else item
                for item in tables_en
            ]
        header_en = result.get("header_fields_en", {})
        if header_en and is_english_target:
            header_en = apply_glossary_to_dict(header_en)
        additional_en = result.get("additional_fields_en", [])
        if additional_en and is_english_target:
            additional_en = [apply_glossary_to_dict(f) if isinstance(f, dict) else f for f in additional_en]

        # Update parsed content
        parsed_content["text"] = text_translated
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
        parsed_content["language"] = target_code

        print(f"  ✅ Translation to {target_lang}: confidence {t_conf}% (attempt {attempt + 1})")
        return parsed_content

    # If all retries failed, return with original text
    parsed_content["metadata"] = metadata
    return parsed_content


async def _do_translate(client, content: str, is_retry: bool, target_language: str = "English") -> dict | None:
    """Execute a single translation attempt to the specified target language."""
    retry_note = ""
    if is_retry:
        retry_note = f"IMPORTANT: Previous translation had issues. Be MORE precise. Translate EVERY word to {target_language}."

    glossary = build_glossary_prompt_section()

    # Build language-specific instructions
    is_english = target_language.lower().strip() == "english"
    
    if is_english:
        lang_instruction = "Translate EVERY word/character to English. Leave NOTHING in Japanese."
        company_instruction = "Company names: Use the glossary above. If not in glossary, transliterate (e.g. スガタ商事 → Sugata Trading)."
        product_instruction = "Product names: Use glossary if available. Otherwise transliterate katakana (do NOT literally translate)."
        tech_instruction = "Technical terms: Use industry-standard English (primer, sealer, filler, top coat, etc.)"
    else:
        lang_instruction = f"Translate EVERY word/character to {target_language}. Leave NOTHING in the source language."
        company_instruction = f"Company names: Transliterate properly into {target_language}. Keep well-known international names as-is."
        product_instruction = f"Product names: Transliterate brand names into {target_language}. Do NOT literally translate brand/product names."
        tech_instruction = f"Technical terms: Use industry-standard {target_language} equivalents for paint/coating terminology."

    prompt = f"""You are a world-class translator for business documents (paint/coating industry).
Translate the following content into **{target_language}**.
{retry_note}

{glossary}

TRANSLATION RULES:
1. {lang_instruction}
2. {company_instruction}
3. {product_instruction}
4. Keep model numbers, codes, dates, phone/fax numbers EXACTLY as written.
5. {tech_instruction}
6. Size notation: "15K" → "15kg", "kgS" → "kg set"
7. Translate table/line item data row by row — do NOT skip any rows.
8. If content is already in {target_language}, return it unchanged with is_already_english=true.

RETURN ONLY A SINGLE JSON OBJECT with this structure:

{{"text_en": "Complete {target_language} translation of the text section",
"tables_en": [translated table/line item rows preserving structure],
"header_fields_en": {{translated header fields}},
"additional_fields_en": [translated additional fields],
"original_language": "ja",
"is_already_english": false,
"translation_confidence": 90}}

CONTENT TO TRANSLATE:
{content}"""

    try:
        config_params = {
            "temperature": 0.02 if is_retry else 0.05,
            "max_output_tokens": 16384,
            "response_mime_type": "application/json",
        }

        try:
            response = await client.aio.models.generate_content(
                model=settings.GEMINI_TRANSLATION_MODEL,
                contents=prompt,
                config=genai.types.GenerateContentConfig(**config_params)
            )
        except Exception as json_mode_err:
            # Fallback: if response_mime_type isn't supported, try without it
            if "response_mime_type" in str(json_mode_err).lower() or "json" in str(json_mode_err).lower():
                print(f"  ⚠️ Translation JSON mode not supported, using text mode")
                response = await client.aio.models.generate_content(
                    model=settings.GEMINI_TRANSLATION_MODEL,
                    contents=prompt,
                    config=genai.types.GenerateContentConfig(
                        temperature=0.02 if is_retry else 0.05,
                        max_output_tokens=16384,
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
            print(f"  ⚠️ Translation: Empty response from model")
            return None

        result = extract_json_from_response(raw)
        if not result:
            preview = raw[:500].replace('\n', '\\n')
            print(f"  ⚠️ Translation: JSON parse failed")
            print(f"     Raw response preview: {preview}")
        return result

    except Exception as e:
        print(f"  ❌ Translation error: {str(e)}")
        return None
