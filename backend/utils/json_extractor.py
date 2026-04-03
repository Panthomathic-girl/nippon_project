import json
import re


def extract_json_from_response(raw_text: str) -> dict:
    """
    Bulletproof JSON extraction from LLM responses.
    Handles: markdown blocks, multiple JSON blocks, extra text around JSON.
    Always returns the BEST (most complete) JSON found.
    """
    if not raw_text:
        return {}

    # Strategy 1: Direct parse (cleanest case)
    try:
        return json.loads(raw_text.strip())
    except json.JSONDecodeError:
        pass

    # Strategy 2: Remove all markdown code block wrappers
    cleaned = raw_text
    # Remove ```json ... ``` or ``` ... ```
    cleaned = re.sub(r'```(?:json)?\s*', '', cleaned)
    cleaned = cleaned.strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Strategy 3: Find ALL JSON objects in the text and pick the best one
    json_blocks = []

    # Find all {...} blocks using brace matching
    brace_depth = 0
    start_idx = None
    for i, char in enumerate(raw_text):
        if char == '{':
            if brace_depth == 0:
                start_idx = i
            brace_depth += 1
        elif char == '}':
            brace_depth -= 1
            if brace_depth == 0 and start_idx is not None:
                candidate = raw_text[start_idx:i + 1]
                try:
                    parsed = json.loads(candidate)
                    json_blocks.append(parsed)
                except json.JSONDecodeError:
                    pass
                start_idx = None

    if not json_blocks:
        return {}

    # Pick the most complete JSON block (the one with most non-empty values)
    def score_json(obj):
        """Score a JSON object by how many non-empty values it has."""
        score = 0
        for key, value in obj.items():
            if value is None or value == "" or value == [] or value == {} or value == 0:
                continue
            if isinstance(value, list) and len(value) > 0:
                # Check if list items have actual content
                has_content = False
                for item in value:
                    if isinstance(item, dict):
                        for v in item.values():
                            if v and v != "" and v != 0:
                                has_content = True
                                break
                    elif item:
                        has_content = True
                if has_content:
                    score += 5  # Tables with data are very valuable
                continue
            score += 1
        return score

    # Sort by completeness, pick the best
    json_blocks.sort(key=score_json, reverse=True)
    return json_blocks[0]
