import json
import re
from typing import Any
from google import genai
from groq import Groq
from config import settings
from utils.json_extractor import extract_json_from_response
from utils.glossary import build_glossary_prompt_section, apply_glossary_to_text

IGNORED_KEYS = {
    "source",
    "extraction_method",
    "text_original",
    "text_en",
    "table_data",
    "line_items",
    "header_fields",
    "header_fields_en",
    "additional_fields",
    "additional_fields_en",
    "extracted_json",
    "pages_processed",
    "per_page_confidence",
    "translation_confidence",
    "is_already_english",
    "original_language",
    "confidence_score",
    "document_type",
    "is_handwritten",
    "schema_generation",
    "normalized_fields_count",
    "dynamic_fields_count",
    "line_items_count",
    "page_dimensions",
    "source_regions",
    "word_boxes",
    "tables_original",
    "tables_translated",
    "fields",
    "normalized",
    "field_key",
    "bounding_boxes",
}

STANDARD_FIELD_DEFS = {
    "common": {
        "supplier": "Supplier",
        "buyer": "Buyer",
        "document_number": "Document Number",
        "document_date": "Document Date",
        "currency": "Currency",
        "notes": "Notes",
    },
    "purchase_order": {
        "po_number": "PO Number",
        "order_date": "Order Date",
        "delivery_date": "Delivery Date",
        "ship_to": "Ship To",
        "payment_terms": "Payment Terms",
        "total_amount": "Total Amount",
    },
    "invoice": {
        "invoice_number": "Invoice Number",
        "invoice_date": "Invoice Date",
        "due_date": "Due Date",
        "bill_to": "Bill To",
        "payment_terms": "Payment Terms",
        "total_amount": "Total Amount",
    },
}

FIELD_ALIASES = {
    "po_number": ["po_number", "po no", "po number", "purchase_order_number", "purchase order number", "order_no"],
    "invoice_number": ["invoice_number", "invoice no", "invoice number", "bill number"],
    "supplier": ["supplier", "vendor", "seller", "supplier_name", "vendor_name"],
    "buyer": ["buyer", "customer", "purchaser", "buyer_name", "customer_name"],
    "order_date": ["order_date", "po_date", "purchase_order_date"],
    "invoice_date": ["invoice_date", "bill_date"],
    "document_date": ["document_date", "date"],
    "delivery_date": ["delivery_date", "ship_date", "delivery"],
    "due_date": ["due_date", "payment_due_date"],
    "ship_to": ["ship_to", "delivery_to", "ship address", "delivery_location"],
    "bill_to": ["bill_to", "billing_to", "billing address"],
    "currency": ["currency"],
    "payment_terms": ["payment_terms", "terms", "payment condition"],
    "total_amount": ["total_amount", "amount", "total", "grand_total", "invoice_total"],
    "notes": ["notes", "remarks", "comment"],
    "document_number": ["document_number", "reference_number", "reference no"],
}


def _get_gemini_client():
    if settings.GOOGLE_API_KEY:
        return genai.Client(api_key=settings.GOOGLE_API_KEY)
    return None


def _is_empty(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    if isinstance(value, (list, dict)) and not value:
        return True
    return False


def _clean_value(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip()
    return value


def _clean_text_for_matching(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _slugify_key(label: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9]+", "_", label.strip().lower()).strip("_")
    return value or "field"


def _labelize(key: str) -> str:
    return key.replace("_", " ").strip().title()


def _infer_type(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)):
        return "number"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return "date"
    return "string"


def _flatten_dict(data: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(_flatten_dict(value, full_key))
        else:
            flat[full_key] = value
    return flat


def _standard_field_keys(category: str) -> dict[str, str]:
    fields = dict(STANDARD_FIELD_DEFS["common"])
    fields.update(STANDARD_FIELD_DEFS.get(category, {}))
    return fields


def _map_to_standard_key(raw_key: str, category: str) -> str | None:
    normalized_key = _slugify_key(raw_key.split(".")[-1])
    valid_keys = _standard_field_keys(category)
    if normalized_key in valid_keys:
        return normalized_key

    for standard_key, aliases in FIELD_ALIASES.items():
        if normalized_key == standard_key or normalized_key in [_slugify_key(alias) for alias in aliases]:
            if standard_key in valid_keys:
                return standard_key
    return None


def _build_field_object(
    key: str,
    label: str,
    value: Any,
    confidence: int,
    source: str,
    is_dynamic: bool = False,
    original_value: Any = None,
    source_key: str | None = None,
    bounding_boxes: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    cleaned_value = _clean_value(value)
    original = _clean_value(original_value if original_value is not None else value)
    return {
        "key": key,
        "label": label,
        "value": cleaned_value,
        "value_english": cleaned_value,
        "value_original": original,
        "confidence": confidence,
        "source": source,
        "is_dynamic": is_dynamic,
        "data_type": _infer_type(cleaned_value),
        "source_key": source_key or key,
        "bounding_boxes": bounding_boxes or [],
    }


def _normalize_line_items(raw_line_items: Any, tables: list[Any], confidence: int) -> list[dict[str, Any]]:
    normalized_rows: list[dict[str, Any]] = []

    def append_row(row: dict[str, Any], index: int, source: str) -> None:
        cleaned = {str(k): _clean_value(v) for k, v in row.items() if not _is_empty(v)}
        if not cleaned:
            return
        normalized_rows.append(
            {
                "row_number": index,
                "fields": cleaned,
                "raw_row": row,
                "confidence": confidence,
                "source": source,
                "field_regions": {},
                "bounding_boxes": [],
            }
        )

    if isinstance(raw_line_items, list):
        for index, row in enumerate(raw_line_items, start=1):
            if isinstance(row, dict):
                append_row(row, index, "vision_ai")

    for table in tables or []:
        if isinstance(table, dict) and isinstance(table.get("data"), list):
            rows = table["data"]
            if rows and all(isinstance(row, dict) for row in rows):
                for index, row in enumerate(rows, start=1):
                    append_row(row, index, "table_parser")
            elif rows and all(isinstance(row, list) for row in rows):
                headers = [str(cell).strip() for cell in rows[0] if not _is_empty(cell)]
                for index, row in enumerate(rows[1:], start=1):
                    mapped = {}
                    for col_index, cell in enumerate(row):
                        header = headers[col_index] if col_index < len(headers) and headers[col_index] else f"column_{col_index + 1}"
                        if not _is_empty(cell):
                            mapped[header] = cell
                    append_row(mapped, index, "table_parser")
        elif isinstance(table, dict) and table.get("sheet") and isinstance(table.get("data"), list):
            for index, row in enumerate(table["data"], start=1):
                if isinstance(row, dict):
                    append_row(row, index, "sheet_parser")

    deduped: list[dict[str, Any]] = []
    seen = set()
    for row in normalized_rows:
        signature = json.dumps(row["fields"], ensure_ascii=False, sort_keys=True)
        if signature in seen:
            continue
        seen.add(signature)
        deduped.append(row)
    return deduped


def _normalize_bbox(region: dict[str, Any]) -> dict[str, Any] | None:
    try:
        page = int(region.get("page") or 1)
        x = float(region.get("x"))
        y = float(region.get("y"))
        width = float(region.get("width"))
        height = float(region.get("height"))
    except (TypeError, ValueError):
        return None

    if width <= 0 or height <= 0:
        return None

    def clamp(value: float) -> float:
        return max(0.0, min(1.0, round(value, 6)))

    return {
        "page": page,
        "x": clamp(x),
        "y": clamp(y),
        "width": clamp(width),
        "height": clamp(height),
        "normalized": bool(region.get("normalized", True)),
        "text": _clean_value(region.get("text", "")),
        "label": _clean_value(region.get("label", "")),
        "field_key": _clean_value(region.get("field_key", "")),
    }


def _dedupe_boxes(boxes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for box in boxes:
        signature = json.dumps(
            {
                "page": box.get("page"),
                "x": box.get("x"),
                "y": box.get("y"),
                "width": box.get("width"),
                "height": box.get("height"),
                "text": box.get("text", ""),
                "field_key": box.get("field_key", ""),
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        if signature in seen:
            continue
        seen.add(signature)
        deduped.append(box)
    return deduped


def _clean_match_text(value: Any) -> str:
    text = re.sub(r"[^\w\u3040-\u30ff\u3400-\u9fff]+", " ", str(value or ""), flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip().lower()


def _tokenize_for_match(value: Any) -> list[str]:
    return [token for token in _clean_match_text(value).split(" ") if token]


def _region_matches_field(region: dict[str, Any], field: dict[str, Any]) -> bool:
    region_keys = {
        _slugify_key(region.get("field_key", "")),
        _slugify_key(region.get("label", "")),
    }
    field_keys = {
        _slugify_key(field.get("key", "")),
        _slugify_key(field.get("source_key", "")),
    }
    if region_keys & field_keys:
        return True

    region_text = _clean_match_text(region.get("text", ""))
    value_candidates = [
        _clean_match_text(field.get("value_original", "")),
        _clean_match_text(field.get("value", "")),
        _clean_match_text(field.get("value_english", "")),
    ]
    return bool(region_text and any(candidate and candidate in region_text for candidate in value_candidates))


def _index_word_boxes(word_boxes: list[dict[str, Any]]) -> dict[int, list[dict[str, Any]]]:
    index: dict[int, list[dict[str, Any]]] = {}
    for box in word_boxes or []:
        normalized = _normalize_bbox(box)
        if not normalized:
            continue
        normalized["text"] = _clean_value(box.get("text", ""))
        index.setdefault(normalized["page"], []).append(normalized)
    return index


def _find_boxes_for_text(value: Any, word_box_index: dict[int, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    tokens = _tokenize_for_match(value)
    if not tokens:
        return []

    for page in sorted(word_box_index):
        page_boxes = word_box_index[page]
        page_tokens = [_clean_match_text(box.get("text", "")) for box in page_boxes]
        token_count = len(tokens)

        if token_count == 1:
            for idx, page_token in enumerate(page_tokens):
                if page_token == tokens[0] or tokens[0] in page_token:
                    return [page_boxes[idx]]
            continue

        for start in range(0, len(page_tokens) - token_count + 1):
            window = page_tokens[start : start + token_count]
            if window == tokens:
                matched = page_boxes[start : start + token_count]
                x = min(box["x"] for box in matched)
                y = min(box["y"] for box in matched)
                right = max(box["x"] + box["width"] for box in matched)
                bottom = max(box["y"] + box["height"] for box in matched)
                return [
                    {
                        "page": page,
                        "x": round(x, 6),
                        "y": round(y, 6),
                        "width": round(right - x, 6),
                        "height": round(bottom - y, 6),
                        "normalized": True,
                        "text": str(value),
                        "field_key": "",
                        "label": "",
                    }
                ]

    return []


def _attach_source_regions(
    normalized_fields: list[dict[str, Any]],
    dynamic_fields: list[dict[str, Any]],
    line_items: list[dict[str, Any]],
    metadata: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    source_regions = metadata.get("source_regions") or {}
    if not isinstance(source_regions, dict):
        source_regions = {}
    field_regions = [region for region in (source_regions.get("fields") or []) if isinstance(region, dict)]
    line_item_regions = [region for region in (source_regions.get("line_items") or []) if isinstance(region, dict)]
    word_box_index = _index_word_boxes(metadata.get("word_boxes") or [])

    for field in normalized_fields + dynamic_fields:
        matched_boxes = [
            box for region in field_regions
            if (box := _normalize_bbox(region)) and _region_matches_field(region, field)
        ]
        if not matched_boxes:
            for candidate in (
                field.get("value_original"),
                field.get("value"),
                field.get("value_english"),
            ):
                matched_boxes = _find_boxes_for_text(candidate, word_box_index)
                if matched_boxes:
                    break
        field["bounding_boxes"] = _dedupe_boxes(matched_boxes)

    for row in line_items:
        row_number = row.get("row_number")
        field_regions_map: dict[str, list[dict[str, Any]]] = {}
        for field_key, value in (row.get("raw_row") or {}).items():
            matched_boxes = []
            for region in line_item_regions:
                region_row_number = region.get("row_number")
                region_field_key = _slugify_key(region.get("field_key", ""))
                if region_row_number == row_number and region_field_key == _slugify_key(field_key):
                    normalized = _normalize_bbox(region)
                    if normalized:
                        matched_boxes.append(normalized)
            if not matched_boxes:
                matched_boxes = _find_boxes_for_text(value, word_box_index)
            if matched_boxes:
                field_regions_map[field_key] = _dedupe_boxes(matched_boxes)

        row["field_regions"] = field_regions_map
        row["bounding_boxes"] = _dedupe_boxes(
            [box for boxes in field_regions_map.values() for box in boxes]
        )

    return normalized_fields, dynamic_fields, line_items


def _extract_regex_fields(text: str, category: str) -> dict[str, Any]:
    """Extract fields using regex patterns — now includes Japanese patterns."""
    extracted: dict[str, Any] = {}
    if not text:
        return extracted

    cleaned_text = _clean_text_for_matching(text)

    # English patterns
    en_patterns = {
        "po_number": r"\b(?:PO(?:\s*Number)?|Purchase\s*Order(?:\s*Number)?)\b[\s:#-]*([A-Z0-9][A-Z0-9\-\/]{2,})",
        "invoice_number": r"\b(?:Invoice(?:\s*Number)?|Invoice\s*No)\b[\s:#-]*([A-Z0-9][A-Z0-9\-\/]{2,})",
        "document_date": r"(\d{4}[\/\-]\d{2}[\/\-]\d{2})",
    }

    # Japanese patterns — crucial for scanned Japanese documents
    ja_patterns = {
        "po_number": r"(?:発注書?(?:NO|No|no|番号)|注文(?:NO|No|no|番号))[\s:#\.\-]*([A-Z0-9][A-Z0-9\-\/]{2,})",
        "invoice_number": r"(?:請求書?(?:NO|No|no|番号))[\s:#\.\-]*([A-Z0-9][A-Z0-9\-\/]{2,})",
        "document_date": r"(?:発注日|請求日|日付)[\s:#\.\-]*(\d{4}[\/\-]\d{1,2}[\/\-]\d{1,2})",
        "delivery_date": r"(?:納期|納品日|配達日)[\s:#\.\-]*(\d{4}[\/\-]\d{1,2}[\/\-]\d{1,2})",
    }

    valid_keys = _standard_field_keys(category)

    # Try English patterns first
    for key, pattern in en_patterns.items():
        if key not in valid_keys:
            continue
        match = re.search(pattern, cleaned_text, flags=re.IGNORECASE)
        if match:
            candidate = match.group(1).strip(" :-/#")
            if len(candidate) >= 3:
                extracted[key] = candidate

    # Then Japanese patterns (only if not already found)
    for key, pattern in ja_patterns.items():
        if key in extracted or key not in valid_keys:
            continue
        match = re.search(pattern, cleaned_text)
        if match:
            candidate = match.group(1).strip(" :-/#")
            if len(candidate) >= 3:
                extracted[key] = candidate

    return extracted


async def _ai_extract_fields(parsed_dict: dict[str, Any], category: str, file_type: str, target_language: str = "English") -> dict[str, Any]:
    client = _get_gemini_client()
    if not client:
        return {}

    metadata = parsed_dict.get("metadata", {}) or {}
    extracted_json = metadata.get("extracted_json", {}) or {}
    tables_original = metadata.get("tables_original") or []
    prompt_payload = {
        "file_type": file_type,
        "category": category,
        "text": (parsed_dict.get("text") or "")[:5000],
        "text_original": (metadata.get("text_original") or "")[:5000],
        "tables": parsed_dict.get("tables", [])[:10],
        "tables_original": tables_original[:10],
        "vision_payload": extracted_json,
    }

    glossary = build_glossary_prompt_section()
    
    # Determine if target is English for language-specific instructions
    is_english = target_language.lower().strip() == "english"
    
    if is_english:
        value_instruction = '- In line_items "fields", put TRANSLATED ENGLISH values for ALL cell values. Transliterate ALL katakana product names to English (e.g., ファインウレタン → Fine Urethane, シリコンセラ → Silicone Cera). Do NOT leave ANY Japanese characters in "fields" values.'
        company_instruction = '- Company names: Use glossary. 日本ペイント = "Nippon Paint", NOT "Japan Paint".'
    else:
        value_instruction = f'- In line_items "fields", put TRANSLATED {target_language.upper()} values for ALL cell values. Transliterate ALL katakana product names to {target_language}. Do NOT leave ANY Japanese characters in "fields" values.'
        company_instruction = f'- Company names: Transliterate properly into {target_language}. Keep well-known international names as-is.'

    prompt = f"""You are building a dynamic extraction schema for a Japanese business document (paint/coating industry).
Translate all extracted values into **{target_language}**.

{glossary}

Create a normalized field list and a dynamic field schema from the content.

Rules:
- Use standard keys when obvious: po_number, invoice_number, supplier, buyer, order_date, invoice_date, delivery_date, due_date, ship_to, bill_to, currency, payment_terms, total_amount, notes, document_number, document_date.
{company_instruction}
- Product names: Transliterate from katakana, do NOT literally translate.
- Put document-level extras that do not fit standard keys into dynamic_fields.
- Do NOT put internal metadata keys (source, extraction_method, etc.) into dynamic_fields.
- Keep line items separate in line_items.
{value_instruction}
- In line_items "raw_row", put the ORIGINAL JAPANESE values exactly as they appear in the source document.
- Report ACTUAL confidence (50-100). Do NOT inflate.
- Return ONLY valid JSON.
- The "summary" field MUST be written in **{target_language}**.

JSON format:
{{
  "normalized_fields": [
    {{
      "key": "po_number",
      "label": "PO Number",
      "value": "PO-001",
      "value_original": "PO-001",
      "value_english": "PO-001",
      "confidence": 92,
      "source": "ai_schema",
      "is_dynamic": false,
      "data_type": "string"
    }}
  ],
  "dynamic_fields": [
    {{
      "key": "warehouse_code",
      "label": "Warehouse Code",
      "value": "WH-01",
      "value_original": "WH-01",
      "value_english": "WH-01",
      "confidence": 88,
      "source": "ai_schema",
      "is_dynamic": true,
      "data_type": "string"
    }}
  ],
  "line_items": [
    {{
      "row_number": 1,
      "fields": {{"product_name": "Primer", "quantity": "12", "unit": "kg"}},
      "raw_row": {{"product_name": "プライマー", "quantity": "12", "unit": "kg"}},
      "confidence": 90,
      "source": "ai_schema"
    }}
  ],
  "summary": "A concise 2-4 sentence {target_language} summary describing the document type, parties involved, key items, and purpose."
}}

Document content:
{json.dumps(prompt_payload, ensure_ascii=False)}"""

    try:
        config_params = {
            "temperature": 0.1,
            "max_output_tokens": 16384,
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
                print(f"  ⚠️ Field schema JSON mode not supported, using text mode")
                response = await client.aio.models.generate_content(
                    model=settings.GEMINI_TEXT_MODEL,
                    contents=prompt,
                    config=genai.types.GenerateContentConfig(
                        temperature=0.1,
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
            print(f"  ⚠️ Field schema: Empty response from model")
            return {}

        result = extract_json_from_response(raw)
        if not result:
            preview = raw[:500].replace('\n', '\\n')
            print(f"  ⚠️ Field schema: JSON parse failed")
            print(f"     Raw response preview: {preview}")
        return result or {}
    except Exception as e:
        print(f"  ❌ Field schema extraction error: {str(e)}")
        return {}


def _merge_field_lists(primary: list[dict[str, Any]], secondary: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for field in secondary + primary:
        key = field.get("key")
        if not key:
            continue
        if _slugify_key(key) in IGNORED_KEYS:
            continue
        if key not in merged or _is_empty(merged[key].get("value")):
            merged[key] = field
    return list(merged.values())


def _sanitize_ai_normalized_fields(
    fields: list[dict[str, Any]],
    category: str,
    confidence: int,
) -> list[dict[str, Any]]:
    sanitized: list[dict[str, Any]] = []
    valid_keys = _standard_field_keys(category)

    for field in fields:
        raw_key = str(field.get("key", "")).strip()
        if not raw_key:
            continue

        standard_key = _map_to_standard_key(raw_key, category)
        if not standard_key:
            standard_key = _map_to_standard_key(field.get("label", ""), category)
        if not standard_key:
            continue

        value = field.get("value")
        if _is_empty(value):
            continue

        sanitized.append(
            _build_field_object(
                standard_key,
                valid_keys[standard_key],
                value,
                int(field.get("confidence") or confidence),
                field.get("source", "ai_schema"),
                is_dynamic=False,
                original_value=field.get("value_original"),
                source_key=raw_key,
            )
        )

    return sanitized


def _sanitize_ai_dynamic_fields(fields: list[dict[str, Any]], confidence: int) -> list[dict[str, Any]]:
    sanitized: list[dict[str, Any]] = []

    for field in fields:
        raw_key = str(field.get("key", "")).strip()
        label = str(field.get("label", "")).strip()
        value = field.get("value")
        if not raw_key or _is_empty(value):
            continue

        slug_key = _slugify_key(raw_key)
        if slug_key in IGNORED_KEYS:
            continue

        sanitized.append(
            _build_field_object(
                slug_key,
                label or _labelize(slug_key),
                value,
                int(field.get("confidence") or confidence),
                field.get("source", "ai_schema"),
                is_dynamic=True,
                original_value=field.get("value_original"),
                source_key=raw_key,
            )
        )

    return sanitized


def _dedupe_overlapping_standard_fields(fields: list[dict[str, Any]], category: str) -> list[dict[str, Any]]:
    by_key = {field["key"]: field for field in fields if field.get("key")}

    if category == "purchase_order":
        primary_key = "order_date"
    elif category == "invoice":
        primary_key = "invoice_date"
    else:
        primary_key = ""

    if primary_key and primary_key in by_key and "document_date" in by_key:
        primary_value = _clean_text_for_matching(str(by_key[primary_key].get("value", "")))
        doc_value = _clean_text_for_matching(str(by_key["document_date"].get("value", "")))
        if primary_value and primary_value == doc_value:
            by_key.pop("document_date", None)

    if "document_number" in by_key:
        for specific_key in ("po_number", "invoice_number"):
            if specific_key in by_key:
                specific_value = _clean_text_for_matching(str(by_key[specific_key].get("value", "")))
                doc_value = _clean_text_for_matching(str(by_key["document_number"].get("value", "")))
                if specific_value and specific_value == doc_value:
                    by_key.pop("document_number", None)
                    break

    ordered_keys = [field["key"] for field in fields if field.get("key") in by_key]
    return [by_key[key] for key in ordered_keys]


def _line_item_signature(fields: dict[str, Any]) -> str:
    normalized = {}
    for key, value in (fields or {}).items():
        if _is_empty(value):
            continue
        if isinstance(value, str):
            normalized[key] = _clean_text_for_matching(value).lower()
        else:
            normalized[key] = value
    return json.dumps(normalized, ensure_ascii=False, sort_keys=True)


def _dedupe_line_items(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    deduped: list[dict[str, Any]] = []
    seen_signatures: set[str] = set()
    for row in rows:
        signature = _line_item_signature(row.get("fields", {}))
        if not signature or signature in seen_signatures:
            continue
        seen_signatures.add(signature)
        deduped.append(row)
    return deduped


# ──────────────────────────────────────────────────────────────────
# Value Validation — ensures extracted values are plausible
# ──────────────────────────────────────────────────────────────────

def _validate_field_value(key: str, value: Any) -> bool:
    """
    Validate that an extracted field value is plausible.
    Returns False for obviously wrong values.
    """
    if _is_empty(value):
        return False

    str_value = str(value).strip()

    # PO/Invoice numbers should be alphanumeric codes, not names
    if key in ("po_number", "invoice_number", "document_number"):
        # Must contain at least one digit
        if not re.search(r"\d", str_value):
            return False
        # Should not be very long prose
        if len(str_value) > 50:
            return False

    # Amounts should be numeric or contain numeric portions
    if key == "total_amount":
        # Must contain at least one digit
        if not re.search(r"\d", str_value):
            return False

    # Dates should match date patterns
    if key in ("order_date", "invoice_date", "delivery_date", "due_date", "document_date"):
        # Should contain digits in a date-like pattern
        if not re.search(r"\d{2,4}[\-\/\.年]\d{1,2}[\-\/\.月]\d{1,2}", str_value):
            # Also accept Japanese date formats like 令和X年
            if not re.search(r"\d", str_value):
                return False

    # Supplier/buyer shouldn't be just a number
    if key in ("supplier", "buyer"):
        if str_value.isdigit():
            return False

    return True


async def build_dynamic_field_payload(parsed_dict: dict[str, Any], category: str, file_type: str, target_language: str = "English") -> dict[str, Any]:
    metadata = parsed_dict.get("metadata", {}) or {}
    extracted_json = metadata.get("extracted_json", {}) or {}
    base_confidence = int(parsed_dict.get("confidence_score") or 80)
    standard_defs = _standard_field_keys(category)
    is_english_target = target_language.lower().strip() == "english"

    normalized_fields: list[dict[str, Any]] = []
    dynamic_fields: list[dict[str, Any]] = []
    consumed_dynamic_keys: set[str] = set()

    # ── Build lookup of original Japanese values from untranslated header fields ──
    # This ensures "Original Fields" in the UI always show the original
    # Japanese values, not the English translations.
    original_jp_lookup: dict[str, Any] = {}
    _original_header = extracted_json.get("header_fields", {})
    if isinstance(_original_header, dict):
        for _raw_key, _val in _flatten_dict(_original_header).items():
            if _is_empty(_val):
                continue
            _leaf = _raw_key.split(".")[-1]
            _std_key = _map_to_standard_key(_raw_key, category)
            if _std_key:
                original_jp_lookup[_std_key] = _val
            original_jp_lookup[_slugify_key(_leaf)] = _val

    # Translated (English) sources FIRST, then original Japanese as fallback.
    # The first source to provide a value for a standard key wins.
    candidate_sources: list[tuple[str, Any]] = [
        ("translated_header_fields", extracted_json.get("header_fields_en", {})),
        ("vision_header_fields", extracted_json.get("header_fields", {})),
        ("vision_payload", extracted_json),
        ("metadata", metadata),
    ]

    for source_name, candidate in candidate_sources:
        if not isinstance(candidate, dict):
            continue
        for raw_key, value in _flatten_dict(candidate).items():
            if _is_empty(value):
                continue
            leaf_key = raw_key.split(".")[-1]
            standard_key = _map_to_standard_key(raw_key, category)
            if standard_key:
                # VALIDATION: Check that the value is plausible for this field
                if not _validate_field_value(standard_key, value):
                    continue
                if not any(field["key"] == standard_key for field in normalized_fields):
                    # Apply glossary correction only for English target
                    corrected_value = apply_glossary_to_text(str(value)) if isinstance(value, str) and is_english_target else value
                    normalized_fields.append(
                        _build_field_object(
                            standard_key,
                            standard_defs[standard_key],
                            corrected_value,
                            base_confidence,
                            source_name,
                            source_key=leaf_key,
                            original_value=original_jp_lookup.get(standard_key),
                        )
                    )
                continue

            slug_key = _slugify_key(leaf_key)
            if slug_key in IGNORED_KEYS or slug_key in consumed_dynamic_keys:
                continue
            # Skip dynamic fields with very short or meaningless values
            if isinstance(value, str) and len(value.strip()) < 2:
                continue
            dynamic_fields.append(
                _build_field_object(
                    slug_key,
                    _labelize(slug_key),
                    value,
                    max(base_confidence - 5, 1),
                    source_name,
                    is_dynamic=True,
                    source_key=leaf_key,
                    original_value=original_jp_lookup.get(slug_key),
                )
            )
            consumed_dynamic_keys.add(slug_key)

    regex_fields = _extract_regex_fields(
        (parsed_dict.get("text") or "") + "\n" + (metadata.get("text_original") or ""),
        category,
    )
    for key, value in regex_fields.items():
        if _validate_field_value(key, value):
            if not any(field["key"] == key for field in normalized_fields):
                normalized_fields.append(
                    _build_field_object(
                        key,
                        standard_defs[key],
                        value,
                        max(base_confidence - 10, 1),
                        "regex_text",
                        source_key=key,
                        original_value=original_jp_lookup.get(key),
                    )
                )

    line_items = _normalize_line_items(
        extracted_json.get("line_items") or extracted_json.get("table_data"),
        parsed_dict.get("tables", []),
        base_confidence,
    )

    ai_payload = await _ai_extract_fields(parsed_dict, category, file_type, target_language=target_language)
    ai_normalized = _sanitize_ai_normalized_fields(
        [field for field in ai_payload.get("normalized_fields", []) if isinstance(field, dict)],
        category,
        base_confidence,
    )
    ai_dynamic = _sanitize_ai_dynamic_fields(
        [field for field in ai_payload.get("dynamic_fields", []) if isinstance(field, dict)],
        base_confidence,
    )
    ai_line_items = [row for row in ai_payload.get("line_items", []) if isinstance(row, dict)]

    # Validate AI-extracted normalized fields
    ai_normalized = [
        field for field in ai_normalized
        if _validate_field_value(field.get("key", ""), field.get("value"))
    ]

    normalized_fields = _merge_field_lists(ai_normalized, normalized_fields)
    normalized_fields = _dedupe_overlapping_standard_fields(normalized_fields, category)
    dynamic_fields = _merge_field_lists(ai_dynamic, dynamic_fields)
    dynamic_fields = [
        field for field in dynamic_fields
        if _slugify_key(field.get("key", "")) not in IGNORED_KEYS
    ]

    # Merge line items with proper language separation:
    # - fields: English (translated values for Translated Table)
    # - raw_row: Japanese (original values for Original Table)
    tables_original = metadata.get("tables_original") or []
    _orig_rows: list[dict[str, Any]] = []
    for tbl in tables_original:
        if isinstance(tbl, dict):
            _orig_rows.append(tbl)

    if ai_line_items:
        ai_deduped = _dedupe_line_items(ai_line_items)
        if line_items:
            line_items = _dedupe_line_items(line_items)
            # Merge AI's properly separated fields (EN) and raw_row (JP)
            for i, item in enumerate(line_items):
                if i < len(ai_deduped):
                    ai_item = ai_deduped[i]
                    ai_fields = ai_item.get("fields", {})
                    if ai_fields:
                        item["fields"] = {str(k): _clean_value(v) for k, v in ai_fields.items() if not _is_empty(v)}
                    ai_raw = ai_item.get("raw_row", {})
                    if ai_raw:
                        item["raw_row"] = ai_raw
                elif i < len(_orig_rows):
                    item["raw_row"] = _orig_rows[i]
        else:
            line_items = ai_deduped
    elif line_items:
        line_items = _dedupe_line_items(line_items)
        # Attach Japanese raw_row from tables_original
        for i, item in enumerate(line_items):
            if i < len(_orig_rows):
                item["raw_row"] = _orig_rows[i]

    normalized_fields, dynamic_fields, line_items = _attach_source_regions(
        normalized_fields,
        dynamic_fields,
        line_items,
        metadata,
    )

    field_schema = []
    for field in normalized_fields:
        field_schema.append(
            {
                "key": field["key"],
                "label": field["label"],
                "data_type": field.get("data_type", "string"),
                "is_dynamic": False,
                "source": field.get("source", "generated"),
            }
        )
    for field in dynamic_fields:
        field_schema.append(
            {
                "key": field["key"],
                "label": field["label"],
                "data_type": field.get("data_type", "string"),
                "is_dynamic": True,
                "source": field.get("source", "generated"),
            }
        )

    # Extract summary from AI payload
    summary = ai_payload.get("summary", "")
    if not summary and parsed_dict.get("text"):
        # Fallback: use first 300 chars of translated text as summary
        summary = (parsed_dict["text"] or "")[:300].strip()
        if len(parsed_dict.get("text", "")) > 300:
            summary += "..."

    return {
        "normalized_fields": normalized_fields,
        "dynamic_fields": dynamic_fields,
        "field_schema": field_schema,
        "line_items": line_items,
        "summary": summary,
    }
