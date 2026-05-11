import json
import re
from typing import Any
from openai import AsyncOpenAI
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
    "currency",
}

STANDARD_FIELD_DEFS = {
    "common": {
        "supplier": "Supplier",
        "buyer": "Buyer",
        "document_number": "Document Number",
        "document_date": "Document Date",
        "document_title": "Document Title",
        "from_department": "From (Department/Society)",
        "contact_info": "Contact Info",
        "tel": "TEL",
        "fax": "FAX",
        "buyer_contact": "Buyer Contact",
        "person_in_charge": "Person In Charge",
        "subtotal": "Subtotal",
        "tax_rate": "Tax Rate",
        "tax_amount": "Tax Amount",
        "discount": "Discount",
        "total_amount": "Total Amount",
        "payment_method": "Payment Method",
        "payment_terms": "Payment Terms",
        "bank_details": "Bank Details",
        "address": "Address",
        "delivery_method": "Delivery Method",
        "notes": "Notes",
    },
    "purchase_order": {
        "po_number": "PO Number",
        "order_date": "Order Date",
        "delivery_date": "Delivery Date",
        "ship_to": "Ship To",
        "tracking_number": "Tracking Number",
    },
    "invoice": {
        "invoice_number": "Invoice Number",
        "invoice_date": "Invoice Date",
        "due_date": "Due Date",
        "bill_to": "Bill To",
    },
    "quotation": {
        "quotation_number": "Quotation Number",
        "quotation_date": "Quotation Date",
        "valid_until": "Valid Until",
    },
    "delivery_note": {
        "delivery_note_number": "Delivery Note Number",
        "delivery_date": "Delivery Date",
        "ship_to": "Ship To",
        "tracking_number": "Tracking Number",
    },
    "receipt": {
        "receipt_number": "Receipt Number",
        "receipt_date": "Receipt Date",
    },
}

FIELD_ALIASES = {
    "po_number": ["po_number", "po no", "po number", "purchase_order_number", "purchase order number", "order_no", "order_number"],
    "invoice_number": ["invoice_number", "invoice no", "invoice number", "bill number", "invoice_no"],
    "supplier": ["supplier", "vendor", "seller", "supplier_name", "vendor_name", "from", "issued_by"],
    "buyer": ["buyer", "customer", "purchaser", "buyer_name", "customer_name", "invoice_to", "issued_to", "bill_to_name", "name"],
    "order_date": ["order_date", "po_date", "purchase_order_date"],
    "invoice_date": ["invoice_date", "bill_date"],
    "document_date": ["document_date", "date"],
    "delivery_date": ["delivery_date", "ship_date", "delivery"],
    "due_date": ["due_date", "payment_due_date"],
    "ship_to": ["ship_to", "delivery_to", "ship address", "delivery_location", "delivery_destination"],
    "bill_to": ["bill_to", "billing_to", "billing address"],
    "payment_terms": ["payment_terms", "terms", "payment condition", "payment_conditions"],
    "payment_method": ["payment_method", "pay_method", "method_of_payment"],
    "bank_details": ["bank_details", "bank_info", "bank_name", "account_number", "bank_account"],
    "subtotal": ["subtotal", "sub_total", "net_total", "net_amount"],
    "tax_rate": ["tax_rate", "tax_percent", "tax_percentage", "vat_rate", "tax"],
    "tax_amount": ["tax_amount", "vat_amount", "tax_total", "vat_tax"],
    "discount": ["discount", "discount_amount"],
    "total_amount": ["total_amount", "amount", "total", "grand_total", "invoice_total", "final_total"],
    "tracking_number": ["tracking_number", "tracking_no", "shipment_number"],
    "notes": ["notes", "remarks", "comment", "terms_and_conditions"],
    "document_number": ["document_number", "reference_number", "reference no", "ref_number"],
    "document_title": ["document_title", "title"],
    "from_department": ["from_department", "from_society_budget", "from_society", "from_budget", "from", "department", "society_budget"],
    "contact_info": ["contact_info", "contact", "phone", "email"],
    "tel": ["tel", "telephone", "tel_number", "phone_number", "denwa", "tel_no"],
    "fax": ["fax", "facsimile", "fax_number", "fax_no", "fakkusu"],
    "buyer_contact": ["buyer_contact", "customer_contact"],
    "person_in_charge": ["person_in_charge", "authorized_person", "signatory", "approved_by", "prepared_by"],
    "address": ["address", "adress", "addr", "mailing_address", "postal_address", "company_address"],
    "delivery_method": ["delivery_method", "delivery_type", "shipping_method", "haitatsu_houhou", "nouhin_houhou"],
}


def _get_openai_client():
    if settings.OPENAI_API_KEY:
        return AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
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
        x = float(region.get("x", 0))
        y = float(region.get("y", 0))
        width = float(region.get("width", 0))
        height = float(region.get("height", 0))
    except (TypeError, ValueError):
        return None

    if width <= 0 or height <= 0:
        return None

    # Logic to handle [0-1], [0-100] (%), or [0-1000] (AI Vision standard)
    # If any value is > 1.1, we assume it's NOT in 0-1 range.
    if any(v > 1.1 for v in [x, y, width, height]):
        if any(v > 100 for v in [x, y, width, height]):
            # Assume 0-1000 range
            x, y, width, height = x/1000.0, y/1000.0, width/1000.0, height/1000.0
        else:
            # Assume 0-100 percentage range
            x, y, width, height = x/100.0, y/100.0, width/100.0, height/100.0

    def clamp(value: float) -> float:
        return max(0.0, min(1.0, round(value, 6)))

    return {
        "page": page,
        "x": clamp(x),
        "y": clamp(y),
        "width": clamp(width),
        "height": clamp(height),
        "normalized": True,
        "text": _clean_value(region.get("text", "")),
        "label": _clean_value(region.get("label", "")),
        "field_key": _clean_value(region.get("field_key", "")),
    }


def _dedupe_boxes(boxes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not boxes:
        return []
    # Deduplicate based on rounded coordinates to prevent "two shades" from jitter
    deduped: list[dict[str, Any]] = []
    seen: set[str] = set()
    for box in boxes:
        # Use a 0.002 tolerance (roughly 2 pixels on a 1000px page)
        rx = round(float(box.get("x", 0)), 3)
        ry = round(float(box.get("y", 0)), 3)
        rw = round(float(box.get("width", 0)), 3)
        rh = round(float(box.get("height", 0)), 3)
        p = int(box.get("page", 1))
        
        signature = f"{p}-{rx}-{ry}-{rw}-{rh}"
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


def _region_matches_field(region: dict[str, Any], field: dict[str, Any], category: str = "common") -> bool:
    # 1. Direct Key/Label Slug Match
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

    # 2. Alias-based Fuzzy Match (High Precision)
    # Check if ANY alias for the field key matches ANY region key/label
    field_key = field.get("key", "")
    aliases = set([field_key]) | set(FIELD_ALIASES.get(field_key, []))
    slug_aliases = {_slugify_key(a) for a in aliases}
    
    if region_keys & slug_aliases:
        return True

    # 3. Value-based text match (Fallback)
    region_text = _clean_match_text(region.get("text", ""))
    value_candidates = [
        _clean_match_text(field.get("value_original", "")),
        _clean_match_text(field.get("value", "")),
    ]
    return bool(region_text and any(candidate and candidate in region_text for candidate in value_candidates))


def _index_word_boxes(metadata: dict[str, Any]) -> dict[int, list[dict[str, Any]]]:
    index: dict[int, list[dict[str, Any]]] = {}
    
    # 1. Harvest from digital word_boxes (PDF only)
    for box in metadata.get("word_boxes") or []:
        normalized = _normalize_bbox(box)
        if normalized:
            index.setdefault(normalized["page"], []).append(normalized)
            
    # 2. Harvest from Vision AI fragments (Scanned Image/PDF)
    # This is the "Master Map" used for force-mapping
    source_regions = metadata.get("source_regions") or {}
    fragments = source_regions.get("fragments") or []
    for frag in fragments:
        normalized = _normalize_bbox(frag)
        if normalized:
            # CRITICAL: Must preserve text to allow force-mapping search
            normalized["text"] = _clean_match_text(frag.get("text", ""))
            index.setdefault(normalized["page"], []).append(normalized)
            
    return index


def _normalize_for_search(text: Any) -> str:
    """
    Remove all non-alphanumeric characters for a robust 'elastic' search.
    PO-2026-015 -> po2026015
    """
    return re.sub(r"[^\w\u3040-\u30ff\u3400-\u9fff]+", "", str(text or ""), flags=re.UNICODE).lower()


def _find_boxes_for_text(value: Any, word_box_index: dict[int, list[dict[str, Any]]], preferred_center: tuple[float, float] | None = None) -> list[dict[str, Any]]:
    """
    Search for all occurrences of the extracted 'value' and return the one
    best matching or geometrically closest to the preferred_center (x, y).
    """
    target = _normalize_for_search(value)
    if not target or len(target) < 2:
        return []

    best_match = []
    min_distance = float("inf")

    for page in sorted(word_box_index):
        page_boxes = word_box_index[page]
        page_stream = ""
        box_indices_by_char: list[int] = []
        
        for box_idx, box in enumerate(page_boxes):
            content = box.get("text", "")
            norm_content = _normalize_for_search(content)
            if not norm_content:
                continue
            page_stream += norm_content
            box_indices_by_char.extend([box_idx] * len(norm_content))
            
        # Find ALL matches using regex/find iteration
        import re
        for match in re.finditer(re.escape(target), page_stream):
            match_start = match.start()
            match_end = match.end()
            
            # Map chars back to boxes
            # (Use set then sort for unique contributing boxes)
            indices = sorted(list(set(box_indices_by_char[match_start:match_end])))
            candidate_boxes = [page_boxes[idx] for idx in indices]
            
            if not candidate_boxes:
                continue

            if preferred_center is None:
                # If no preference, return the first one as before
                return candidate_boxes

            # Calculate geometric center of this candidate cluster
            cx = sum(b.get("x", 0) + b.get("width", 0)/2 for b in candidate_boxes) / len(candidate_boxes)
            cy = sum(b.get("y", 0) + b.get("height", 0)/2 for b in candidate_boxes) / len(candidate_boxes)
            
            dist = (cx - preferred_center[0])**2 + (cy - preferred_center[1])**2
            
            # EXCLUSIVITY GUARD: If the match is in a completely different quadrant
            # (e.g., distance > 0.15 normalized), it's likely a duplicate we should ignore.
            if dist > 0.15:
                continue

            if dist < min_distance:
                min_distance = dist
                best_match = candidate_boxes

    return best_match

def _expand_to_cluster(boxes: list[dict[str, Any]], page_boxes: list[dict[str, Any]], field: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Search for neighboring label text (e.g., 'Invoice No:') near the matched value.
    This creates the 'Full Coverage' highlight the user requested.
    """
    if not boxes or not field.get("label"):
        return boxes
        
    label_norm = _normalize_for_search(field.get("label", ""))
    if not label_norm or len(label_norm) < 3:
        return boxes
        
    # Get the bounding box of the current match
    first = boxes[0]
    fx, fy = first.get("x", 0), first.get("y", 0)
    
    # Simple heuristic: Look for boxes on the same horizontal cluster (y-proximity)
    # and immediately to the left (x-proximity)
    extra_boxes = []
    for box in page_boxes:
        bx, by = box.get("x", 0), box.get("y", 0)
        # Same row (within 1% height) and within 30% width of the match
        if abs(by - fy) < 0.01 and 0 < (fx - bx) < 0.3:
            content = _normalize_for_search(box.get("text", ""))
            if content and (content in label_norm or label_norm in content):
                extra_boxes.append(box)
                
    return _dedupe_boxes(extra_boxes + boxes)


def _broad_key_match(region_key: str, field_key: str) -> bool:
    """
    Broad key matching that handles common key variations between
    the Vision AI's source_regions and our normalized field keys.
    """
    if not region_key or not field_key:
        return False
    rk = _slugify_key(region_key)
    fk = _slugify_key(field_key)
    if rk == fk:
        return True
    # Check if one contains the other (e.g., "invoice_number" contains "invoice")
    if len(rk) >= 3 and len(fk) >= 3 and (rk in fk or fk in rk):
        return True
    # Check aliases
    for std_key, aliases in FIELD_ALIASES.items():
        slug_aliases = {_slugify_key(a) for a in aliases} | {_slugify_key(std_key)}
        if rk in slug_aliases and fk in slug_aliases:
            return True
        if rk in slug_aliases and fk == _slugify_key(std_key):
            return True
        if fk in slug_aliases and rk == _slugify_key(std_key):
            return True
    return False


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
    word_box_index = _index_word_boxes(metadata)
    has_word_boxes = bool(word_box_index)

    for field in normalized_fields + dynamic_fields:
        matched_boxes = []
        preferred_center = None

        # ── Strategy 1: Direct AI region key match ──
        for region in field_regions:
            if _region_matches_field(region, field):
                box = _normalize_bbox(region)
                if box:
                    preferred_center = (box["x"] + box["width"]/2, box["y"] + box["height"]/2)
                    matched_boxes.append(box)
                    break

        # ── Strategy 2: Broad key match (catches key variations) ──
        if not matched_boxes:
            field_key = field.get("key", "")
            source_key = field.get("source_key", "")
            for region in field_regions:
                region_key = region.get("field_key", "") or region.get("label", "")
                if _broad_key_match(region_key, field_key) or _broad_key_match(region_key, source_key):
                    box = _normalize_bbox(region)
                    if box:
                        preferred_center = (box["x"] + box["width"]/2, box["y"] + box["height"]/2)
                        matched_boxes.append(box)
                        break

        # ── Strategy 3: Value-text match against region text ──
        if not matched_boxes:
            field_value = _clean_match_text(field.get("value_original") or field.get("value", ""))
            if field_value and len(field_value) >= 2:
                for region in field_regions:
                    region_text = _clean_match_text(region.get("text", ""))
                    if region_text and field_value and (field_value in region_text or region_text in field_value):
                        box = _normalize_bbox(region)
                        if box:
                            matched_boxes.append(box)
                            break

        # ── Strategy 4: Master Map word-box search (works for digital PDFs with word_boxes) ──
        if has_word_boxes:
            for candidate in (
                field.get("value_original"),
                field.get("value"),
            ):
                if not candidate or len(str(candidate)) < 2:
                    continue
                ocr_boxes = _find_boxes_for_text(str(candidate), word_box_index, preferred_center=preferred_center)
                if ocr_boxes:
                    normalized_page = ocr_boxes[0].get("page", 1)
                    expanded = _expand_to_cluster(ocr_boxes, word_box_index.get(normalized_page, []), field)
                    matched_boxes.extend(expanded)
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
    client = _get_openai_client()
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

    # Only include glossary for Japanese documents
    detected_lang = (parsed_dict.get("language") or metadata.get("detected_language") or "").lower()
    is_japanese_doc = detected_lang in ("ja", "jp", "japanese")
    glossary_section = ""
    if is_japanese_doc:
        glossary_section = build_glossary_prompt_section()
    
    # Instruction focuses on high-accuracy native extraction
    value_instruction = '- Extract ALL values in their ORIGINAL language exactly as they appear in the document. Do NOT translate. Preserving character-for-character fidelity is mandatory for 100% accuracy.'
    company_instruction = '- Company names: Use the official name as written in the document. Do NOT normalize or translate.'

    # Japanese-specific label instruction
    label_instruction = ''
    if is_japanese_doc:
        label_instruction = '''
🇯🇵 JAPANESE DOCUMENT — MANDATORY LABEL RULES:
- The "label" field for EVERY extracted field MUST be the EXACT Japanese text from the document.
  Example: if document shows "取引先", use "取引先" as label (NOT "Supplier").
  Example: if document shows "合計金額", use "合計金額" as label (NOT "Total Amount").
  Example: if document shows "発注日", use "発注日" as label (NOT "Order Date").
- For dynamic_fields: use the EXACT Japanese label text from the document — NEVER translate.
- If you cannot find the original Japanese label, use the most accurate Japanese term.
- Extract EVERY field visible on the document into either normalized_fields or dynamic_fields.
  DO NOT skip any field. Every label-value pair on the document must appear in the output.
'''

    prompt = f"""You are a high-precision data extraction engine for business documents.
Your goal is 100% ACCURACY in converting unstructured content into structured JSON.

FIELD IDENTIFICATION RULES (CRITICAL):

SUPPLIER vs BUYER:
- On an INVOICE: the company at the TOP (with logo/letterhead) is the SUPPLIER (seller). The party labeled "Invoice to:", "Bill to:", "Customer:", 「御中」, 「様」 is the BUYER.
- On a PURCHASE ORDER/REQUISITION: the company ISSUING the document (logo at top) is the BUYER. The company being ordered FROM is the SUPPLIER.
- 🇯🇵 Japanese: Entity BEFORE 「御中」 or 「様」 = BUYER. Entity with stamp/seal at bottom = SUPPLIER.
- Copy FULL company/person names exactly as written.

DATES:
- "document_date": The PRIMARY issue/creation date. 🇯🇵 Look for 日付、発行日、発注日.
- "delivery_date": Delivery/shipping/required date. 🇯🇵 Look for 納期、納品日、希望納期.
- Copy dates exactly as written (including Japanese era format e.g. 令和6年).

AMOUNTS:
- "total_amount": The FINAL/GRAND total. 🇯🇵 Look for 合計、合計金額、ご請求金額、総額.
- Copy with currency symbols exactly (e.g. "£60,000", "¥8,798", "¥10,000").

FOOTER & SIGNATURES:
- 🇯🇵 Look for 印鑑、ハンコ、払い　0証明、承認欄 at the bottom.
- Extract ALL footer fields as dynamic_fields.
{label_instruction}

Rules:
1. {value_instruction}
2. {company_instruction}
3. Standard keys: po_number, invoice_number, supplier, buyer, order_date, invoice_date, delivery_date, due_date, ship_to, bill_to, payment_terms, total_amount, subtotal, tax_rate, tax_amount, payment_method, bank_details, notes, document_number, document_date, document_title, from_department, contact_info, buyer_contact, person_in_charge, address, delivery_method.
4. LABELS: Use the EXACT heading text from the source document as the "label". 🇯🇵 For Japanese docs, ALWAYS use the Japanese label text — NEVER translate to English.
5. Product names/codes: Extract EXACTLY as written. Do NOT transliterate or translate.
6. line_items: Extract EVERY row. Use EXACT column headers as keys in both "fields" and "raw_row". Do NOT rename columns.
7. Numbers: Preserve exact formatting — "¥60,000" stays as "¥60,000", "¥10,000" stays as "¥10,000".
8. The "summary" field should be written in {target_language}.
9. Report TRUE confidence (50-100).
10. RETURN ONLY VALID JSON.
{glossary_section}

JSON format:
{{
  "normalized_fields": [
    {{
      "key": "invoice_number",
      "label": "請求書番号",
      "value": "INV-2024-001",
      "value_original": "INV-2024-001",
      "value_english": "INV-2024-001",
      "confidence": 95,
      "source": "ai_schema",
      "is_dynamic": false,
      "data_type": "string"
    }}
  ],
  "dynamic_fields": [
    {{
      "key": "furikomi_saki",
      "label": "振込先",
      "value": "サンプル銀行 東京支店 普通口座 1234567",
      "value_original": "サンプル銀行 東京支店 普通口座 1234567",
      "value_english": "サンプル銀行 東京支店 普通口座 1234567",
      "confidence": 90,
      "source": "ai_schema",
      "is_dynamic": true,
      "data_type": "string"
    }},
    {{
      "key": "torokubango",
      "label": "登録番号",
      "value": "T1234567890123",
      "value_original": "T1234567890123",
      "value_english": "T1234567890123",
      "confidence": 95,
      "source": "ai_schema",
      "is_dynamic": true,
      "data_type": "string"
    }}
  ],
  "line_items": [
    {{
      "row_number": 1,
      "fields": {{"\u54c1\u540d": "\u30b5\u30f3\u30d7\u30eb\u5546\u54c1", "\u6570\u91cf": "5", "\u5358\u4fa1": "\u00a510,000", "\u91d1\u984d": "\u00a550,000"}},
      "raw_row": {{"\u54c1\u540d": "\u30b5\u30f3\u30d7\u30eb\u5546\u54c1", "\u6570\u91cf": "5", "\u5358\u4fa1": "\u00a510,000", "\u91d1\u984d": "\u00a550,000"}},
      "confidence": 95,
      "source": "ai_schema"
    }}
  ],
  "summary": "A concise 2-4 sentence {target_language} summary describing the document type, parties involved, key items, and purpose."
}}

CRITICAL LINE ITEMS RULES:
CASE A — Formal table with column headers:
- Use the EXACT column header text from the document as the JSON keys in "fields" and "raw_row".
- 🇯🇵 Japanese columns (品名, 数量, 単価, 金額, 量目, 備考) must be used AS-IS — do NOT rename.
- Extract ALL rows from the table — count them and verify the count.

CASE B — Unstructured handwritten item list (no table borders):
- If the document content contains a list of products/items written as free-form lines (common in Japanese handwritten memos), treat them as line_items.
- Use inferred columns: 「商品名」= item name+code, 「数量」= quantity (e.g. 1セット, 2), 「量目」= weight/amount (e.g. 15kgs, 5kgs)
- Circled numbers in handwritten docs = quantity. Each product line = one row.
- DO NOT put product line items into dynamic_fields.

DOCUMENT STRUCTURE SEPARATION (CRITICAL FOR HANDWRITTEN JAPANESE DOCS):
Handwritten Japanese documents often have MULTIPLE SECTIONS on one page.
You MUST correctly separate them:

■ SECTION 1 — ADDRESSEE / BUYER (top of document):
  - Company/person name + 「様」or「御中」→ put in normalized_fields as "buyer"
  - Example: 「日本ペイント(株) 様」→ buyer = "日本ペイント(株)"
  - Do NOT put this in line_items.

■ SECTION 2 — PRODUCT LIST (middle of document):
  - Lines with product names + quantities/weights → put in line_items[]
  - ONLY product/item lines go here. Each product = one row.

■ SECTION 3 — NOTES / INSTRUCTIONS (below products):
  - Free-form text that is NOT a product: instructions, shipping notes, pricing notes, requests.
  - Example: 「9/16 出荷分の追加色」「工事特価 No.000Mとして」「会社入 お願いします」
  - ALL of this goes into normalized_fields as "notes" — one combined string.
  - Do NOT put notes into line_items or dynamic_fields.

■ SECTION 4 — SENDER / SIGNATURE (bottom of document):
  - Company name with (株)/(有) → normalized_fields "supplier"
  - Person's name (often circled/stamped) → normalized_fields "person_in_charge"
  - Stamp/seal → dynamic_fields with label "印鑑"

RULE: NEVER mix sections. Product lines → line_items ONLY. Notes → "notes" field ONLY. Sender → supplier/person_in_charge ONLY.

CRITICAL FIELD IDENTIFICATION:
- Supplier and buyer MUST follow the identification rules above based on document type.
- All amounts must be copied with exact formatting and currency symbols.
- ALL footer/signature/seal labels MUST be captured in dynamic_fields.
- VERBATIM: Copy ALL text exactly as written. Do NOT change any character, letter, or digit.

Document content:
{json.dumps(prompt_payload, ensure_ascii=False)}"""

    try:
        response = await client.chat.completions.create(
            model=settings.OPENAI_TEXT_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
            max_tokens=16384,
            response_format={"type": "json_object"},
        )

        raw = response.choices[0].message.content if response.choices else None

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

        # Preserve the original document heading label when available
        ai_label = str(field.get("label", "")).strip()
        display_label = ai_label if ai_label else valid_keys[standard_key]

        sanitized.append(
            _build_field_object(
                standard_key,
                display_label,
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
    # Avoid leaking raw technical data into the client-facing UI
    FORBIDDEN_DYNAMIC_KEYS = {"fragments", "source_regions", "text_original", "confidence_score", "tables_original", "extracted_json"}

    for field in fields:
        raw_key = str(field.get("key", "")).strip()
        label = str(field.get("label", "")).strip()
        value = field.get("value")
        if not raw_key or _is_empty(value):
            continue

        slug_key = _slugify_key(raw_key)
        if slug_key in IGNORED_KEYS or slug_key in FORBIDDEN_DYNAMIC_KEYS:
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

    # ── Detect Japanese documents ──
    detected_lang = (
        parsed_dict.get("language")
        or metadata.get("detected_language")
        or extracted_json.get("detected_language")
        or ""
    ).lower()
    is_japanese = detected_lang in ("ja", "jp", "japanese")

    # ── Extract source_labels from OCR output (maps standard_key → original Japanese label) ──
    # e.g. {"supplier": "取引先", "total_amount": "合計金額", "document_date": "発注日"}
    source_labels: dict[str, str] = {}
    if is_japanese:
        raw_source_labels = extracted_json.get("source_labels", {}) or {}
        if isinstance(raw_source_labels, dict):
            for sk, lbl in raw_source_labels.items():
                if sk and lbl and isinstance(lbl, str) and lbl.strip():
                    source_labels[_slugify_key(str(sk))] = lbl.strip()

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
                    # 🇯🇵 For Japanese docs: use the original Japanese label from OCR (e.g. "取引先")
                    # For English docs: use the standard English label (e.g. "Supplier")
                    display_label = source_labels.get(standard_key, standard_defs[standard_key]) if is_japanese else standard_defs[standard_key]
                    normalized_fields.append(
                        _build_field_object(
                            standard_key,
                            display_label,
                            corrected_value,
                            base_confidence,
                            source_name,
                            source_key=leaf_key,
                            original_value=original_jp_lookup.get(standard_key),
                        )
                    )
                continue

            slug_key = _slugify_key(leaf_key)
            # Avoid leaking technical data like 'fragments' or 'extracted_json'
            FORBIDDEN_DYNAMIC_KEYS = {"fragments", "source_regions", "text_original", "confidence_score", "tables_original", "extracted_json"}
            if slug_key in IGNORED_KEYS or slug_key in consumed_dynamic_keys or slug_key in FORBIDDEN_DYNAMIC_KEYS:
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

    # Process additional_fields from OCR (e.g., signatures, authorisation labels)
    # These are extracted by Vision AI but stored separately from header_fields
    ocr_additional = extracted_json.get("additional_fields") or []
    for af in ocr_additional:
        if not isinstance(af, dict):
            continue
        af_key = str(af.get("key", "")).strip()
        af_label = str(af.get("label", "")).strip()
        af_value = af.get("value")
        if not af_key or _is_empty(af_value):
            continue
        slug_key = _slugify_key(af_key)
        if slug_key in IGNORED_KEYS or slug_key in consumed_dynamic_keys:
            continue
        dynamic_fields.append(
            _build_field_object(
                slug_key,
                af_label or _labelize(slug_key),
                af_value,
                max(base_confidence - 5, 1),
                "vision_additional",
                is_dynamic=True,
                source_key=af_key,
            )
        )
        consumed_dynamic_keys.add(slug_key)

    # ── Decide whether to run the SECOND AI extraction call ──
    # The Vision OCR (Step 1) already extracts header_fields, line_items, additional_fields.
    # The code above already maps those into normalized_fields and dynamic_fields.
    # The AI field extraction is a REDUNDANT second pass that adds ~20-25 seconds.
    #
    # SKIP the second AI call when the OCR already provided sufficient structured data:
    # - For ANY language: skip when confidence >= 70% AND we have >= 2 normalized fields
    #   AND we have line_items from OCR (meaning the OCR prompt extracted everything).
    # - Only fall back to AI extraction when OCR data is poor/missing.
    ocr_has_line_items = bool(extracted_json.get("line_items"))
    ocr_has_fields = len(normalized_fields) >= 2
    ocr_confidence_ok = base_confidence >= 70

    if ocr_confidence_ok and ocr_has_fields and ocr_has_line_items:
        print(f"  ⚡ Skipping AI field extraction (OCR confidence {base_confidence}%, {len(normalized_fields)} fields, {len(extracted_json.get('line_items', []))} line items already extracted)")
        ai_payload = {}
    elif ocr_confidence_ok and ocr_has_fields:
        print(f"  ⚡ Skipping AI field extraction (OCR confidence {base_confidence}%, {len(normalized_fields)} fields already extracted — no line items needed)")
        ai_payload = {}
    else:
        print(f"  🔄 Running AI field extraction (OCR confidence {base_confidence}%, {len(normalized_fields)} fields — need more data)")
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
