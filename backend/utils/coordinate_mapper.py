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

# ── Heuristic header zones ─────────────────────────────────────────
# Typical positions for Japanese purchase orders / invoices.
# Keys are standard field names; values are (x, y, width, height) normalised 0‒1.
HEADER_ZONES: dict[str, dict[str, float]] = {
    # Title & document number (top area)
    "document_title":       {"x": 0.30, "y": 0.02, "w": 0.40, "h": 0.05},
    "document_number":      {"x": 0.62, "y": 0.02, "w": 0.34, "h": 0.04},
    "po_number":            {"x": 0.62, "y": 0.02, "w": 0.34, "h": 0.04},
    "invoice_number":       {"x": 0.62, "y": 0.02, "w": 0.34, "h": 0.04},
    # Companies
    "supplier":             {"x": 0.03, "y": 0.07, "w": 0.44, "h": 0.05},
    "buyer":                {"x": 0.55, "y": 0.07, "w": 0.42, "h": 0.05},
    # Dates
    "order_date":           {"x": 0.03, "y": 0.03, "w": 0.28, "h": 0.04},
    "document_date":        {"x": 0.03, "y": 0.03, "w": 0.28, "h": 0.04},
    "invoice_date":         {"x": 0.03, "y": 0.03, "w": 0.28, "h": 0.04},
    "delivery_date":        {"x": 0.03, "y": 0.13, "w": 0.28, "h": 0.04},
    "due_date":             {"x": 0.55, "y": 0.13, "w": 0.40, "h": 0.04},
    # Addresses & details
    "ship_to":              {"x": 0.25, "y": 0.15, "w": 0.50, "h": 0.04},
    "bill_to":              {"x": 0.55, "y": 0.07, "w": 0.42, "h": 0.05},
    "delivery_destination": {"x": 0.20, "y": 0.15, "w": 0.55, "h": 0.04},
    "contact_info":         {"x": 0.55, "y": 0.11, "w": 0.42, "h": 0.04},
    "office_branch":        {"x": 0.03, "y": 0.11, "w": 0.42, "h": 0.04},
    "person_in_charge":     {"x": 0.55, "y": 0.15, "w": 0.40, "h": 0.04},
    # Financials & misc
    "payment_terms":        {"x": 0.55, "y": 0.18, "w": 0.40, "h": 0.04},
    "total_amount":         {"x": 0.60, "y": 0.20, "w": 0.35, "h": 0.04},
    "currency":             {"x": 0.60, "y": 0.17, "w": 0.18, "h": 0.04},
    "notes":                {"x": 0.03, "y": 0.86, "w": 0.50, "h": 0.06},
}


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
            and w > 0.008 and h > 0.008
            and x + w <= 1.05 and y + h <= 1.05
        )
    except (TypeError, ValueError):
        return False


def _field_region(field: dict[str, Any], fallback_row: int, fallback_col: int) -> dict[str, Any]:
    """
    Return the best region dict for a header field.
    Priority: real bounding box → heuristic zone → generic grid position.
    """
    # 1. Try existing bounding boxes (from word_boxes / source_regions)
    bboxes = field.get("bounding_boxes") or []
    if bboxes and _is_valid_bbox(bboxes[0]):
        b = bboxes[0]
        return {
            "page": int(b.get("page", 1)),
            "x": round(float(b["x"]), 5),
            "y": round(float(b["y"]), 5),
            "width": round(float(b["width"]), 5),
            "height": round(float(b["height"]), 5),
        }

    # 2. Heuristic zone for known field keys
    key = field.get("key", "")
    zone = HEADER_ZONES.get(key)
    if zone:
        return {
            "page": 1,
            "x": zone["x"],
            "y": zone["y"],
            "width": zone["w"],
            "height": zone["h"],
        }

    # 3. Generic grid fallback (two‑column layout below the top header area)
    return {
        "page": 1,
        "x": round(0.03 + fallback_col * 0.48, 4),
        "y": round(0.06 + fallback_row * 0.055, 4),
        "width": 0.44,
        "height": 0.04,
    }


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
        row_fallback = color_idx // 2
        col_fallback = color_idx % 2
        color_idx += 1

        region = _field_region(field, row_fallback, col_fallback)

        header_regions.append({
            "field_key": field.get("key", ""),
            "label": field.get("label", field.get("key", "")),
            "value": str(field.get("value", "")),
            "value_original": str(field.get("value_original", "")),
            "color": color,
            "confidence": field.get("confidence", 0),
            "region": region,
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

            for i, ck in enumerate(col_keys):
                cc = COLOR_PALETTE[(col_color_start + i) % len(COLOR_PALETTE)]
                # Try to find the original Japanese label for this column
                label_original = original_col_labels.get(ck, ck.replace("_", " ").title())
                table_columns.append({
                    "column_key": ck,
                    "label": ck.replace("_", " ").title(),
                    "label_original": label_original,
                    "color": cc,
                    "region": {
                        "page": 1,
                        "x": round(table_x + i * col_w, 4),
                        "y": round(table_y, 4),
                        "width": round(col_w, 4),
                        "height": round(table_h, 4),
                    },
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
                    cells.append({
                        "column_key": ck,
                        "value": translated_value,
                        "value_original": original_value,
                        "color": cc,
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
