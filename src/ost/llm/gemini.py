from __future__ import annotations

import os
from pathlib import Path

from ._jsonparse import parse_json_array
from .base import LLMProvider

PROMPT_PATH = Path(__file__).resolve().parents[1] / "parsers" / "prompts" / "generic_extraction.txt"


class GeminiProvider(LLMProvider):
    name = "gemini"
    default_model = "gemini-2.5-pro"

    def __init__(self, model: str | None = None, api_key: str | None = None):
        self.model = model or os.environ.get("OST_GEMINI_MODEL") or self.default_model
        self._api_key = api_key or os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY")
        if not self._api_key:
            raise RuntimeError("GOOGLE_API_KEY (or GEMINI_API_KEY) is not set.")
        import google.generativeai as genai  # noqa: PLC0415
        genai.configure(api_key=self._api_key)
        self._client = genai.GenerativeModel(self.model)

    def chat(self, messages: list[dict], *, temperature: float = 0.2) -> str:
        # Gemini expects a list of {role, parts}. Merge system content into the first user message.
        sys = "\n".join(m["content"] for m in messages if m["role"] == "system")
        history = []
        for m in messages:
            if m["role"] == "system":
                continue
            role = "user" if m["role"] == "user" else "model"
            history.append({"role": role, "parts": [m["content"]]})
        if sys and history and history[0]["role"] == "user":
            history[0]["parts"][0] = sys + "\n\n" + history[0]["parts"][0]
        resp = self._client.generate_content(history, generation_config={"temperature": temperature})
        return resp.text or ""

    def extract_transactions(self, statement_text: str) -> list[dict]:
        prompt = PROMPT_PATH.read_text().replace("{STATEMENT_TEXT}", statement_text)
        resp = self._client.generate_content(prompt, generation_config={"temperature": 0.0})
        return parse_json_array(resp.text or "")
