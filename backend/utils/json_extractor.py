import json
import re


def extract_json_from_response(raw_text: str) -> dict:
    """
    Bulletproof JSON extraction from LLM responses.
    Handles: markdown blocks, thinking model preamble, trailing commas,
    control characters, truncated JSON, and malformed output.
    Always returns the BEST (most complete) JSON found, or {} on failure.
    """
    if not raw_text:
        return {}

    # Strategy 1: Direct parse (cleanest case)
    try:
        return json.loads(raw_text.strip())
    except (json.JSONDecodeError, TypeError):
        pass

    # Strategy 2: Strip markdown code fences properly
    cleaned = _strip_markdown_fences(raw_text)
    try:
        return json.loads(cleaned)
    except (json.JSONDecodeError, TypeError):
        pass

    # Strategy 3: Fix common JSON issues and retry
    fixed = _fix_common_json_issues(cleaned)
    try:
        return json.loads(fixed)
    except (json.JSONDecodeError, TypeError):
        pass

    # Strategy 4: Find ALL JSON objects using brace matching
    json_blocks = _find_json_blocks(raw_text)

    if not json_blocks:
        # Strategy 5: Try fixing the raw text and searching again
        fixed_raw = _fix_common_json_issues(raw_text)
        json_blocks = _find_json_blocks(fixed_raw)

    if not json_blocks:
        # Strategy 6: Try to repair truncated JSON (missing closing braces)
        repaired = _repair_truncated_json(raw_text)
        if repaired:
            return repaired

    if not json_blocks:
        return {}

    # Pick the most complete JSON block (the one with most non-empty values)
    json_blocks.sort(key=_score_json, reverse=True)
    return json_blocks[0]


def _strip_markdown_fences(text: str) -> str:
    """Strip markdown code fences wrapping a JSON block."""
    text = text.strip()

    # Remove ```json ... ``` or ``` ... ```
    # Handle multiline code fences
    pattern = r'^```(?:json|JSON)?\s*\n?(.*?)\n?\s*```\s*$'
    match = re.match(pattern, text, re.DOTALL)
    if match:
        return match.group(1).strip()

    # Also try removing just the opening/closing fence lines
    lines = text.split('\n')
    if lines and re.match(r'^```(?:json|JSON)?\s*$', lines[0].strip()):
        # Find the closing ```
        end_idx = len(lines) - 1
        while end_idx > 0 and not lines[end_idx].strip():
            end_idx -= 1
        if lines[end_idx].strip() == '```':
            return '\n'.join(lines[1:end_idx]).strip()
        else:
            # No closing fence — return everything after opening fence
            return '\n'.join(lines[1:]).strip()

    return text


def _fix_common_json_issues(text: str) -> str:
    """Fix common JSON formatting issues from LLM output."""
    # Remove control characters except newlines and tabs
    text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', text)

    # Remove trailing commas before closing brackets/braces
    text = re.sub(r',\s*([}\]])', r'\1', text)

    # Fix single quotes used as string delimiters (only outside of strings)
    # This is tricky; skip for now as it can break apostrophes

    # Remove any BOM characters
    text = text.replace('\ufeff', '')

    # Fix "true"/"false" that might be capitalized
    text = re.sub(r'\bTrue\b', 'true', text)
    text = re.sub(r'\bFalse\b', 'false', text)
    text = re.sub(r'\bNone\b', 'null', text)

    return text


def _find_json_blocks(text: str) -> list:
    """Find all valid JSON objects in text using brace matching."""
    json_blocks = []
    brace_depth = 0
    start_idx = None
    in_string = False
    escape_next = False

    for i, char in enumerate(text):
        if escape_next:
            escape_next = False
            continue

        if char == '\\' and in_string:
            escape_next = True
            continue

        if char == '"' and not escape_next:
            in_string = not in_string
            continue

        if in_string:
            continue

        if char == '{':
            if brace_depth == 0:
                start_idx = i
            brace_depth += 1
        elif char == '}':
            brace_depth -= 1
            if brace_depth == 0 and start_idx is not None:
                candidate = text[start_idx:i + 1]
                try:
                    parsed = json.loads(candidate)
                    if isinstance(parsed, dict):
                        json_blocks.append(parsed)
                except json.JSONDecodeError:
                    # Try fixing common issues in this candidate
                    fixed = _fix_common_json_issues(candidate)
                    try:
                        parsed = json.loads(fixed)
                        if isinstance(parsed, dict):
                            json_blocks.append(parsed)
                    except json.JSONDecodeError:
                        pass
                start_idx = None

    return json_blocks


def _repair_truncated_json(text: str) -> dict | None:
    """
    Attempt to repair truncated JSON (e.g., max_output_tokens hit).
    Tries adding missing closing brackets/braces.
    """
    # Find the first { in the text
    first_brace = text.find('{')
    if first_brace == -1:
        return None

    candidate = text[first_brace:]
    candidate = _fix_common_json_issues(candidate)

    # Count open braces/brackets
    open_braces = 0
    open_brackets = 0
    in_string = False
    escape_next = False

    for char in candidate:
        if escape_next:
            escape_next = False
            continue
        if char == '\\' and in_string:
            escape_next = True
            continue
        if char == '"':
            in_string = not in_string
            continue
        if in_string:
            continue
        if char == '{':
            open_braces += 1
        elif char == '}':
            open_braces -= 1
        elif char == '[':
            open_brackets += 1
        elif char == ']':
            open_brackets -= 1

    if open_braces > 0 or open_brackets > 0:
        # Remove trailing partial content (e.g., incomplete string)
        # Find last complete value
        candidate = candidate.rstrip()
        if candidate.endswith(','):
            candidate = candidate[:-1]

        # Close any open strings
        if candidate.count('"') % 2 != 0:
            candidate += '"'

        # Add closing brackets and braces
        candidate += ']' * max(0, open_brackets)
        candidate += '}' * max(0, open_braces)

        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    return None


def _score_json(obj: dict) -> int:
    """Score a JSON object by how many non-empty values it has."""
    score = 0
    for key, value in obj.items():
        if value is None or value == "" or value == [] or value == {} or value == 0:
            continue
        if isinstance(value, list) and len(value) > 0:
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
        if isinstance(value, dict) and value:
            score += 3  # Nested objects with content
            continue
        score += 1
    return score
