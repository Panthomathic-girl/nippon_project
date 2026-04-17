"""
Domain-specific glossary for Japanese paint/coating industry terminology.

This glossary ensures consistent, accurate translation of:
- Company names (preserved as-is, not literally translated)
- Product names and brand names
- Industry-standard technical terms
- Document structure terminology
"""

# ──────────────────────────────────────────────────────────────────
# Company / Brand Names — NEVER literally translate these
# ──────────────────────────────────────────────────────────────────
COMPANY_NAMES = {
    "日本ペイント": "Nippon Paint",
    "ニッペ": "Nippe (Nippon Paint)",
    "日本ペイント株式会社": "Nippon Paint Co., Ltd.",
    "日本ペイント（株）": "Nippon Paint Co., Ltd.",
    "日本ペイントマリン": "Nippon Paint Marine",
    "関西ペイント": "Kansai Paint",
    "エスケー化研": "SK Kaken",
    "大日本塗料": "Dai Nippon Toryo",
    "中国塗料": "Chugoku Marine Paints",
    "スガタ商事": "Sugata Trading Co.",
    "（株）": "Co., Ltd.",
    "(株)": "Co., Ltd.",
}

# ──────────────────────────────────────────────────────────────────
# Product Names — Transliterate, don't literally translate
# ──────────────────────────────────────────────────────────────────
PRODUCT_NAMES = {
    # Primers
    "NKMコート": "NKM Coat",
    "NKMプライマー": "NKM Primer",
    "ファインパーフェクトトップ": "Fine Perfect Top",
    "ファインパーフェクトベスト": "Fine Perfect Best",
    "ファインウレタン": "Fine Urethane",
    "ファインシリコンフレッシュ": "Fine Silicon Fresh",
    "ホワイトベースコート": "White Base Coat",
    "マスターフィラー": "Master Filler",
    "パーフェクトフィラー": "Perfect Filler",
    "タニエース": "Tani Ace",
    "DANシリコンセラ": "DAN Silicon Sera",
    "DANフレッシュR": "DAN Fresh R",
    "Hi-CRデラックスエコ": "Hi-CR Deluxe Eco",
    "ケンエースG": "Ken Ace G",
    "ケンエースG2": "Ken Ace G-II",
    "1液ファインウレタン": "1-Component Fine Urethane",
    "2液ファインウレタン": "2-Component Fine Urethane",
    "オーデフレッシュ": "Aude Fresh",
    "水性ケンエース": "Water-Based Ken Ace",
    "ニッペ浸透シーラー": "Nippe Penetrating Sealer",

    # Common product suffixes/descriptors
    "プライマー": "Primer",
    "シーラー": "Sealer",
    "フィラー": "Filler",
    "トップコート": "Top Coat",
    "ベースコート": "Base Coat",
    "下塗り": "Undercoat",
    "中塗り": "Intermediate Coat",
    "上塗り": "Top Coat",
    "仕上げ": "Finish Coat",
    "錆止め": "Rust Preventive",
    "黒さび": "Black Rust (Preventive)",
}

# ──────────────────────────────────────────────────────────────────
# Document Structure / Business Terms
# ──────────────────────────────────────────────────────────────────
DOCUMENT_TERMS = {
    # Document types
    "発注書": "Purchase Order",
    "注文書": "Order Form",
    "請求書": "Invoice",
    "納品書": "Delivery Note",
    "見積書": "Quotation",
    "受領書": "Receipt",

    # Header fields
    "発注日": "Order Date",
    "発注No": "PO Number",
    "発注NO": "PO Number",
    "発注番号": "PO Number",
    "発注書NO": "PO Number",
    "発注書No": "PO Number",
    "発注書no": "PO Number",
    "納期指定日": "Requested Delivery Date",
    "納期": "Delivery Date",
    "納期回答": "Delivery Date Response",

    # Table columns
    "商品名/規格": "Product Name / Specification",
    "商品名": "Product Name",
    "品名": "Product Name",
    "規格": "Specification",
    "容量": "Capacity/Volume",
    "発注数": "Order Quantity",
    "発注単価": "Order Unit Price",
    "単価": "Unit Price",
    "金額": "Amount",
    "数量": "Quantity",
    "運賃": "Freight/Shipping Cost",
    "小口": "Small Lot",

    # Organizational
    "営業所": "Sales Office",
    "発注担当": "Order Person in Charge",
    "担当": "Person in Charge",
    "備考": "Remarks",
    "入荷先": "Delivery Destination",
    "納品書先": "Delivery Note Destination",
    "出荷日付": "Shipping Date",
    "出荷場所": "Shipping Location",
    "区域便区入れ": "Regional Delivery Zone",

    # Locations
    "東日本支店": "East Japan Branch",
    "西日本支店": "West Japan Branch",
    "仙台": "Sendai",
    "東京": "Tokyo",
    "大阪": "Osaka",

    # Units
    "缶": "Can(s)",
    "個": "Piece(s)",
    "本": "Unit(s)",
    "セット": "Set(s)",
}

# ──────────────────────────────────────────────────────────────────
# Size/Unit Notation Mappings
# ──────────────────────────────────────────────────────────────────
UNIT_MAPPINGS = {
    "K": "kg",
    "k": "kg",
    "kgS": "kg set",
    "KgS": "kg set",
    "kgs": "kg set",
    "L": "L (liters)",
    "缶": "can(s)",
}


def build_glossary_prompt_section() -> str:
    """
    Build a concise glossary section for inclusion in LLM prompts.
    This ensures the model uses correct, consistent translations.
    """
    lines = []
    lines.append("GLOSSARY — Use these exact translations:")

    lines.append("\nCompany/Brand Names (DO NOT literally translate):")
    for jp, en in COMPANY_NAMES.items():
        lines.append(f"  {jp} → {en}")

    lines.append("\nProduct Names (transliterate, do not literally translate):")
    for jp, en in list(PRODUCT_NAMES.items())[:25]:  # Top 25 to keep prompt manageable
        lines.append(f"  {jp} → {en}")

    lines.append("\nDocument/Business Terms:")
    for jp, en in list(DOCUMENT_TERMS.items())[:30]:  # Top 30
        lines.append(f"  {jp} → {en}")

    lines.append("\nSize Notation:")
    for code, meaning in UNIT_MAPPINGS.items():
        lines.append(f"  {code} = {meaning}")

    return "\n".join(lines)


def apply_glossary_to_text(text: str) -> str:
    """
    Post-process translated text by applying glossary corrections.
    Fixes common mistranslations that LLMs make.
    """
    if not text:
        return text

    # Common LLM mistranslations to fix
    corrections = {
        "Japan Paint": "Nippon Paint",
        "Japanese Paint": "Nippon Paint",
        "Japan paint": "Nippon Paint",
        "Nihon Paint": "Nippon Paint",
        "Nippe Paint": "Nippe (Nippon Paint)",
    }

    result = text
    for wrong, correct in corrections.items():
        result = result.replace(wrong, correct)

    return result


def apply_glossary_to_dict(data: dict) -> dict:
    """
    Recursively apply glossary corrections to all string values in a dict.
    """
    if not isinstance(data, dict):
        return data

    result = {}
    for key, value in data.items():
        if isinstance(value, str):
            result[key] = apply_glossary_to_text(value)
        elif isinstance(value, dict):
            result[key] = apply_glossary_to_dict(value)
        elif isinstance(value, list):
            result[key] = [
                apply_glossary_to_dict(item) if isinstance(item, dict)
                else apply_glossary_to_text(item) if isinstance(item, str)
                else item
                for item in value
            ]
        else:
            result[key] = value

    return result
