"""
Post-processing validation for OCR-extracted data.

Fixes common Vision AI errors on handwritten documents:
1. Unit consistency — if most rows use 'k', auto-correct lone 'ℓ' to 'k'
2. Empty cell detection — flag values that were likely hallucinated
3. Anti-hallucination — remove fields whose values look fabricated
"""

import re
from collections import Counter
from typing import Any


# ──────────────────────────────────────────────────────────────────
# 1. Unit Consistency Validation
# ──────────────────────────────────────────────────────────────────

# Common unit patterns in Japanese paint/chemical industry documents
UNIT_PATTERN = re.compile(r'^(\d+\.?\d*)\s*(kg|kgS|k|g|ℓ|L|l|t)$', re.IGNORECASE)

# Confusion pairs: the AI frequently swaps these
UNIT_CONFUSION_MAP = {
    'ℓ': 'k',   # ℓ (liter) ↔ k (kilo) — most common confusion
    'L': 'k',   # Same confusion in uppercase
    'l': 'k',   # lowercase L
}


def _extract_unit(value: Any) -> str | None:
    """Extract the unit suffix from a value like '15k', '16ℓ', '14.00 kgS'."""
    if not isinstance(value, str):
        value = str(value)
    value = value.strip()
    match = UNIT_PATTERN.match(value)
    if match:
        return match.group(2)
    # Also check for bare unit suffix (no space)
    bare_match = re.match(r'^(\d+\.?\d*)(k|g|ℓ|L|l|kg|kgS|t)$', value, re.IGNORECASE)
    if bare_match:
        return bare_match.group(2)
    return None


def _replace_unit(value: str, old_unit: str, new_unit: str) -> str:
    """Replace a unit suffix in a value string."""
    # Handle both '16ℓ' and '16.00 ℓ' formats
    pattern = re.compile(re.escape(old_unit) + r'$', re.IGNORECASE)
    return pattern.sub(new_unit, value)


def fix_unit_consistency(line_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    If the majority of line items use unit 'k' (kilo) but a few use 'ℓ' (liter),
    auto-correct the minority to match the majority.
    
    This catches the common handwritten confusion where 'k' looks like 'ℓ'.
    Only corrects when the minority is ≤ 30% of total.
    """
    if not line_items or len(line_items) < 3:
        return line_items  # Need at least 3 rows to detect a pattern

    # Collect all units from the 量目 / weight / unit columns
    unit_column_keys = {'量目', '容量', 'unit', 'weight', '単位'}
    
    units_found: list[tuple[int, str, str, str]] = []  # (row_idx, field_key, original_value, unit)
    
    for idx, row in enumerate(line_items):
        fields = row.get('fields', {})
        raw_row = row.get('raw_row', {})
        
        for key in list(fields.keys()) + list(raw_row.keys()):
            if key.lower() in {k.lower() for k in unit_column_keys}:
                value = str(fields.get(key, '') or raw_row.get(key, ''))
                unit = _extract_unit(value)
                if unit:
                    units_found.append((idx, key, value, unit))
    
    if len(units_found) < 3:
        return line_items  # Not enough data to detect pattern
    
    # Count unit frequencies (normalize to base units for comparison)
    def normalize_unit(u: str) -> str:
        """Normalize unit to base form for comparison."""
        u_lower = u.lower()
        if u_lower in ('k', 'kg', 'kgs'):
            return 'k_family'
        if u_lower in ('ℓ', 'l'):
            return 'l_family'
        if u_lower in ('g',):
            return 'g_family'
        return u_lower
    
    unit_counts = Counter(normalize_unit(u) for _, _, _, u in units_found)
    
    if len(unit_counts) < 2:
        return line_items  # All same unit family, no correction needed
    
    # Find the dominant unit family
    dominant_family, dominant_count = unit_counts.most_common(1)[0]
    total = sum(unit_counts.values())
    
    # Only correct if the dominant family has ≥ 70% of all units
    if dominant_count / total < 0.7:
        return line_items  # Too mixed to auto-correct safely
    
    # Find minority entries that should be corrected
    corrections_made = 0
    for idx, key, original_value, unit in units_found:
        if normalize_unit(unit) != dominant_family:
            # This is a minority unit — likely a misread
            if dominant_family == 'k_family' and normalize_unit(unit) == 'l_family':
                # ℓ → k correction
                new_value = _replace_unit(original_value, unit, 'k')
                if key in line_items[idx].get('fields', {}):
                    line_items[idx]['fields'][key] = new_value
                if key in line_items[idx].get('raw_row', {}):
                    line_items[idx]['raw_row'][key] = new_value
                corrections_made += 1
            elif dominant_family == 'l_family' and normalize_unit(unit) == 'k_family':
                # k → ℓ correction (reverse case)
                new_value = _replace_unit(original_value, unit, 'ℓ')
                if key in line_items[idx].get('fields', {}):
                    line_items[idx]['fields'][key] = new_value
                if key in line_items[idx].get('raw_row', {}):
                    line_items[idx]['raw_row'][key] = new_value
                corrections_made += 1
    
    if corrections_made > 0:
        print(f"  🔄 Unit consistency fix: corrected {corrections_made} unit(s) to match majority ({dominant_family})")
    
    return line_items


# ──────────────────────────────────────────────────────────────────
# 2. Empty Cell / Hallucination Detection
# ──────────────────────────────────────────────────────────────────

def remove_hallucinated_notes(normalized_fields: list[dict[str, Any]], line_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """
    If the 'notes' field contains text that also appears inside a line item's 
    備考 column, remove it from the notes field (it's a per-row remark, not 
    a document-level note).
    """
    notes_field = None
    notes_idx = None
    for idx, field in enumerate(normalized_fields):
        if field.get('key') == 'notes':
            notes_field = field
            notes_idx = idx
            break
    
    if not notes_field or not notes_field.get('value'):
        return normalized_fields
    
    notes_value = str(notes_field['value']).strip()
    if not notes_value:
        return normalized_fields
    
    # Collect all 備考 column values from line items
    remark_keys = {'備考', 'remarks', 'notes', 'comment', 'bikou'}
    line_item_remarks = set()
    for row in line_items:
        for key_source in ('fields', 'raw_row'):
            source = row.get(key_source, {})
            for key, value in source.items():
                if key.lower() in {k.lower() for k in remark_keys} or key == '備考':
                    if value and str(value).strip():
                        line_item_remarks.add(str(value).strip())
    
    if not line_item_remarks:
        return normalized_fields
    
    # Check if notes content is just a copy of line item remarks
    notes_clean = re.sub(r'\s+', '', notes_value)
    for remark in line_item_remarks:
        remark_clean = re.sub(r'\s+', '', remark)
        if remark_clean and (remark_clean in notes_clean or notes_clean in remark_clean):
            # Notes is a duplicate of a line item remark — remove it
            print(f"  🧹 Removed hallucinated notes (was duplicate of line item 備考)")
            normalized_fields[notes_idx]['value'] = ''
            normalized_fields[notes_idx]['value_original'] = ''
            normalized_fields[notes_idx]['value_english'] = ''
            return normalized_fields
    
    # Also check for very short notes that look fabricated
    # (e.g., notes that are just fragments of table cell text)
    for remark in line_item_remarks:
        # Check if notes is a mangled version of a remark (>60% character overlap)
        notes_chars = set(notes_clean)
        remark_chars = set(re.sub(r'\s+', '', remark))
        if notes_chars and remark_chars:
            overlap = len(notes_chars & remark_chars) / max(len(notes_chars), 1)
            if overlap > 0.6 and len(notes_clean) < len(remark_clean) * 1.5:
                print(f"  🧹 Removed likely hallucinated notes (high overlap with line item 備考)")
                normalized_fields[notes_idx]['value'] = ''
                normalized_fields[notes_idx]['value_original'] = ''
                normalized_fields[notes_idx]['value_english'] = ''
                return normalized_fields
    
    return normalized_fields


# ──────────────────────────────────────────────────────────────────
# 3. Master Post-Processing Entry Point
# ──────────────────────────────────────────────────────────────────

def postprocess_extraction(field_payload: dict[str, Any]) -> dict[str, Any]:
    """
    Run all post-processing validation on the extracted field payload.
    Called after field_schema extraction, before storing to DB.
    """
    normalized_fields = field_payload.get('normalized_fields', [])
    line_items = field_payload.get('line_items', [])
    
    # 1. Fix unit consistency (k ↔ ℓ confusion)
    line_items = fix_unit_consistency(line_items)
    
    # 2. Remove hallucinated notes (line item 備考 leaking into header notes)
    normalized_fields = remove_hallucinated_notes(normalized_fields, line_items)
    
    field_payload['normalized_fields'] = normalized_fields
    field_payload['line_items'] = line_items
    
    return field_payload
