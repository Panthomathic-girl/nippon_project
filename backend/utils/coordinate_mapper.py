"""
Coordinate mapper for color-coded document validation overlays.

Generates structured region mappings for header fields and table columns.
Uses a combination of:
1. Actual bounding boxes from OCR (when valid)
2. Heuristic zone-based positions for Japanese business documents (fallback)

This provides reliable, consistent color-coded regions for the frontend
validation view even when Vision AI can't give accurate pixel coordinates.
"""

from typing import Any
try:
    from utils.field_schema import _slugify_key
except ImportError:
    import re
    def _slugify_key(label: str) -> str:
        value = re.sub(r"[^a-zA-Z0-9]+", "_", label.strip().lower()).strip("_")
        return value or "field"

# ── Color Palette ──────────────────────────────────────────────────
# 10 distinct, visually separable colors for headers + table columns.
COLOR_PALETTE = [
    "#53D08B",  # green
    "#4A86FF",  # blue
    "#F4B043",  # gold
    "#FB8C3C",  # orange
    "#8B68FF",  # purple
    "#F15DAA",  # pink
    "#63C7FF",  # cyan
    "#CA7C2C",  # brown
    "#E85D5D",  # red
    "#91A1FF",  # lavender
]

# ── Heuristic header zones REMOVED ──────────────────────────────────
# As per requirement, we no longer use zone-based guesstimates.
# Highlighting now relies exclusively on OCR token mapping.
HEADER_ZONES: dict[str, dict[str, float]] = {}


# ── Helpers ────────────────────────────────────────────────────────

def _is_valid_bbox(bbox: dict[str, Any] | None) -> bool:
    """Return True only if the bounding box is plausible (non-zero, inside [0,1])."""
    if not bbox or not isinstance(bbox, dict):
        return False
    try:
        x = float(bbox.get("x", 0))
        y = float(bbox.get("y", 0))
        w = float(bbox.get("width", 0))
        h = float(bbox.get("height", 0))
        # Must have positive size and be inside the normalised canvas
        return (
            0 <= x <= 1 and 0 <= y <= 1
            and w > 0.002 and h > 0.002
            and x + w <= 1.05 and y + h <= 1.05
        )
    except (TypeError, ValueError):
        return False


def _field_regions(field: dict[str, Any]) -> list[dict[str, Any]]:
    """
    Return all tight bounding boxes for a header field.
    Only returns regions if actual OCR boxes were mapped to the value.
    Returns: list of {page, x, y, width, height}
    """
    bboxes = field.get("bounding_boxes") or []
    valid_boxes = []
    
    for b in bboxes:
        if _is_valid_bbox(b):
            # Extreme high-precision padding (0.001 = 0.1% of page size)
            pad_x = 0.001
            pad_y = 0.001
            valid_boxes.append({
                "page": int(b.get("page", 1)),
                "x": round(max(0, float(b["x"]) - pad_x), 5),
                "y": round(max(0, float(b["y"]) - pad_y), 5),
                "width": round(min(1.0, float(b["width"]) + (pad_x * 2)), 5),
                "height": round(min(1.0, float(b["height"]) + (pad_y * 2)), 5),
            })
            
    return valid_boxes


# ── Main entry point ──────────────────────────────────────────────

def generate_color_regions(
    normalized_fields: list[dict[str, Any]],
    dynamic_fields: list[dict[str, Any]],
    line_items: list[dict[str, Any]],
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """
    Generate a ``color_regions`` payload consumed by the frontend.

    Returns
    -------
    {
        "header_regions": [
            {
                "field_key": "supplier",
                "label": "Supplier",
                "value": "Nippon Paint Co., Ltd.",
                "value_original": "日本ペイント (株)",
                "color": "#53D08B",
                "confidence": 92,
                "region": {"page": 1, "x": 0.03, "y": 0.07, "width": 0.44, "height": 0.05}
            }, ...
        ],
        "table_columns": [
            {
                "column_key": "product_name",
                "label": "Product Name",
                "color": "#F15DAA",
                "region": {"page": 1, "x": 0.02, "y": 0.28, "width": 0.32, "height": 0.55}
            }, ...
        ],
        "table_rows": [
            {
                "row_number": 1,
                "cells": [
                    {"column_key": "product_name", "value": "DAN Silicon Cera...", "color": "#F15DAA"},
                    {"column_key": "quantity", "value": "12", "color": "#63C7FF"},
                ],
                "confidence": 85
            }, ...
        ]
    }
    """

    color_idx = 0
    header_regions: list[dict[str, Any]] = []

    # ── Header fields ──────────────────────────────────────────────
    all_fields = list(normalized_fields) + list(dynamic_fields)
    for field in all_fields:
        color = COLOR_PALETTE[color_idx % len(COLOR_PALETTE)]
        color_idx += 1

        regions = _field_regions(field)
        status = "mapped" if regions else "unmapped"

        header_regions.append({
            "field_key": field.get("key", ""),
            "label": field.get("label", field.get("key", "")),
            "value": str(field.get("value", "")),
            "value_original": str(field.get("value_original", "")),
            "color": color,
            "confidence": field.get("confidence", 0),
            "status": status,
            "bboxes": regions,
            # Placeholder for single-box backward compatibility if needed by existing UI logic
            "region": regions[0] if regions else None,
        })

    # ── Table columns + rows ───────────────────────────────────────
    table_columns: list[dict[str, Any]] = []
    table_rows: list[dict[str, Any]] = []

    if line_items:
        # Collect ordered unique column keys across all rows
        col_keys: list[str] = []
        seen_keys: set[str] = set()
        for item in line_items:
            for k in (item.get("fields") or {}):
                if k not in seen_keys:
                    col_keys.append(k)
                    seen_keys.add(k)

        if col_keys:
            n_header = len(all_fields)
            # Adaptive table Y position based on header density
            if n_header <= 2:
                table_y = 0.12
            elif n_header <= 4:
                table_y = 0.22
            elif n_header <= 7:
                table_y = 0.28
            else:
                table_y = 0.34

            table_h = max(0.10, 0.92 - table_y)
            table_x = 0.02
            table_w = 0.96
            n_cols = len(col_keys)
            col_w = table_w / n_cols

            # Assign a color per column (continuing from the header palette)
            col_color_start = color_idx

            # Build a lookup for original Japanese column headers.
            # Strategy: use tables_original (pre-translation tables from metadata)
            # to map translated column keys → original Japanese column headers.
            original_col_labels: dict[str, str] = {}

            tables_original = metadata.get("tables_original") or []
            if tables_original:
                # Get the translated tables too for position-based mapping
                tables_translated = metadata.get("tables_translated") or []
                # If translated tables aren't stored separately, try to infer from line_items
                if not tables_translated:
                    # Build translated column order from line_items fields
                    translated_keys_ordered = col_keys
                    # Get original column headers from the first original table row
                    original_headers: list[str] = []
                    for tbl in tables_original:
                        if isinstance(tbl, dict):
                            if not original_headers:
                                original_headers = list(tbl.keys())
                            break
                        elif isinstance(tbl, list) and len(tbl) > 0:
                            if isinstance(tbl[0], dict):
                                original_headers = list(tbl[0].keys())
                            break

                    # Map by position: original col i → translated col i
                    for i, orig_hdr in enumerate(original_headers):
                        if i < len(translated_keys_ordered):
                            original_col_labels[translated_keys_ordered[i]] = orig_hdr

            # Fallback: check raw_row keys from line_items
            if not original_col_labels:
                for item in line_items:
                    raw_row = item.get("raw_row") or {}
                    for raw_key in raw_row:
                        slug = raw_key.replace(" ", "_").lower()
                        if slug not in original_col_labels:
                            original_col_labels[slug] = raw_key

            # Group cell-level OCR regions by column key
            source_regions = metadata.get("source_regions") or {}
            line_item_regions = source_regions.get("line_items") or []
            column_bboxes: dict[str, list[dict[str, Any]]] = {}
            for reg in line_item_regions:
                if not _is_valid_bbox(reg): continue
                key = reg.get("field_key", "")
                if key:
                    column_bboxes.setdefault(key, []).append({
                        "page": int(reg.get("page", 1)),
                        "x": round(float(reg["x"]), 5),
                        "y": round(float(reg["y"]), 5),
                        "width": round(float(reg["width"]), 5),
                        "height": round(float(reg["height"]), 5),
                    })

            for i, ck in enumerate(col_keys):
                cc = COLOR_PALETTE[(col_color_start + i) % len(COLOR_PALETTE)]
                label_original = original_col_labels.get(ck, ck.replace("_", " ").title())
                
                bboxes = column_bboxes.get(ck, [])
                
                table_columns.append({
                    "column_key": ck,
                    "label": ck.replace("_", " ").title(),
                    "label_original": label_original,
                    "color": cc,
                    "bboxes": bboxes,
                    # Simple fallback region for backward compatibility (first cell)
                    "region": bboxes[0] if bboxes else None,
                })

            # Build table rows
            for item in line_items:
                cells: list[dict[str, Any]] = []
                fields = item.get("fields") or {}
                raw_row = item.get("raw_row") or {}
                for i, ck in enumerate(col_keys):
                    cc = COLOR_PALETTE[(col_color_start + i) % len(COLOR_PALETTE)]
                    translated_value = str(fields.get(ck, ""))
                    # Get the original (Japanese) value from raw_row
                    original_value = str(raw_row.get(ck, ""))
                    
                    # Find specific cell match in line_item_regions for this row/column
                    # Use FUZZY matching for keys (e.g. 'product' vs 'product_name')
                    cell_reg_matches = [
                        reg for reg in line_item_regions 
                        if (
                            # Match row number exactly
                            int(reg.get("row_number", 0)) == int(item.get("row_number", 0))
                            and (
                                # Match key exactly OR match after slugifying OR match by field key slug
                                reg.get("field_key") == ck 
                                or _slugify_key(reg.get("field_key", "")) == ck
                                or ck in _slugify_key(reg.get("field_key", ""))
                                or _slugify_key(reg.get("field_key", "")) in ck
                            )
                        )
                    ]
                    
                    cell_bboxes = []
                    for reg in cell_reg_matches:
                        if _is_valid_bbox(reg):
                            # Tightened padding for table cells
                            pad_x, pad_y = 0.001, 0.001
                            cell_bboxes.append({
                                "page": int(reg.get("page", 1)),
                                "x": round(max(0, float(reg["x"]) - pad_x), 5),
                                "y": round(max(0, float(reg["y"]) - pad_y), 5),
                                "width": round(min(1.0, float(reg["width"]) + (pad_x * 2)), 5),
                                "height": round(min(1.0, float(reg["height"]) + (pad_y * 2)), 5),
                            })

                    cells.append({
                        "column_key": ck,
                        "value": translated_value,
                        "value_original": original_value,
                        "color": cc,
                        "bboxes": cell_bboxes
                    })
                table_rows.append({
                    "row_number": item.get("row_number", 0),
                    "cells": cells,
                    "confidence": item.get("confidence", 0),
                })

    return {
        "header_regions": header_regions,
        "table_columns": table_columns,
        "table_rows": table_rows,
    }
