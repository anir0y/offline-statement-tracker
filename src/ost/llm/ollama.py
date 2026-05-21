from __future__ import annotations

import os
from pathlib import Path

import httpx

from ._jsonparse import parse_json_array
from .base import LLMProvider

PROMPT_PATH = Path(__file__).resolve().parents[1] / "parsers" / "prompts" / "generic_extraction.txt"


class OllamaProvider(LLMProvider):
    """Local Ollama runtime. Uses /api/chat with streaming off."""

    name = "ollama"
    default_model = "llama3.1:8b"

    def __init__(self, model: str | None = None, host: str | None = None, timeout: float = 120.0):
        self.model = model or os.environ.get("OST_OLLAMA_MODEL") or self.default_model
        self.host = (host or os.environ.get("OLLAMA_HOST") or "http://localhost:11434").rstrip("/")
        self.timeout = timeout

    def chat(self, messages: list[dict], *, temperature: float = 0.2) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature},
        }
        with httpx.Client(timeout=self.timeout) as client:
            r = client.post(f"{self.host}/api/chat", json=payload)
            r.raise_for_status()
            data = r.json()
        return ((data.get("message") or {}).get("content")) or ""

    def extract_transactions(self, statement_text: str) -> list[dict]:
        prompt = PROMPT_PATH.read_text().replace("{STATEMENT_TEXT}", statement_text)
        text = self.chat([{"role": "user", "content": prompt}], temperature=0.0)
        return parse_json_array(text)
