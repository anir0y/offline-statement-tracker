from __future__ import annotations

import os
from pathlib import Path

from ._jsonparse import parse_json_array
from .base import LLMProvider

PROMPT_PATH = Path(__file__).resolve().parents[1] / "parsers" / "prompts" / "generic_extraction.txt"


class ClaudeProvider(LLMProvider):
    name = "claude"
    default_model = "claude-sonnet-4-6"

    def __init__(self, model: str | None = None, api_key: str | None = None):
        self.model = model or os.environ.get("OST_CLAUDE_MODEL") or self.default_model
        self._api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self._api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set.")
        import anthropic  # noqa: PLC0415
        self._client = anthropic.Anthropic(api_key=self._api_key)

    def chat(self, messages: list[dict], *, temperature: float = 0.2) -> str:
        system = "\n".join(m["content"] for m in messages if m["role"] == "system") or None
        msgs = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"]
        resp = self._client.messages.create(
            model=self.model,
            max_tokens=4096,
            temperature=temperature,
            system=system,
            messages=msgs,
        )
        # Concatenate text blocks.
        chunks = [b.text for b in resp.content if getattr(b, "type", None) == "text"]
        return "".join(chunks)

    def extract_transactions(self, statement_text: str) -> list[dict]:
        prompt = PROMPT_PATH.read_text().replace("{STATEMENT_TEXT}", statement_text)
        text = self.chat([{"role": "user", "content": prompt}], temperature=0.0)
        return parse_json_array(text)
