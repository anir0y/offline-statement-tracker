from __future__ import annotations

from abc import ABC, abstractmethod


class LLMProvider(ABC):
    name: str = "base"
    default_model: str = ""

    @abstractmethod
    def chat(self, messages: list[dict], *, temperature: float = 0.2) -> str:
        """Send a chat completion. messages = [{'role': 'system'|'user'|'assistant', 'content': str}, ...]"""

    @abstractmethod
    def extract_transactions(self, statement_text: str) -> list[dict]:
        """Parse a raw statement into a JSON list of transaction dicts. See prompts/generic_extraction.txt."""
