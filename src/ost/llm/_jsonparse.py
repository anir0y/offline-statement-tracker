from __future__ import annotations

import json
import re


def parse_json_array(text: str) -> list[dict]:
    """Best-effort extraction of a JSON array from LLM output.

    Strips markdown fences, leading prose, and trailing text. Returns [] on failure.
    """
    if not text:
        return []
    s = text.strip()
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s, flags=re.I | re.M)
    # Find the first [ and the matching ].
    start = s.find("[")
    end = s.rfind("]")
    if start == -1 or end == -1 or end < start:
        return []
    try:
        data = json.loads(s[start:end + 1])
    except json.JSONDecodeError:
        return []
    return [d for d in data if isinstance(d, dict)]
