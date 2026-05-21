from __future__ import annotations

import os

from .base import LLMProvider

PROVIDER_NAMES = ("claude", "gemini", "ollama")


def get_provider(name: str | None = None) -> LLMProvider:
    """Return an LLMProvider instance.

    Resolution order:
      1. explicit `name` argument
      2. OST_LLM_PROVIDER env var
      3. default = "claude" (the coding/finance assistant of choice; falls back via env)
    """
    name = (name or os.environ.get("OST_LLM_PROVIDER") or "claude").lower()
    if name not in PROVIDER_NAMES:
        raise ValueError(f"Unknown LLM provider {name!r}. Choose one of {PROVIDER_NAMES}.")

    if name == "claude":
        from .claude import ClaudeProvider  # noqa: PLC0415
        return ClaudeProvider()
    if name == "gemini":
        from .gemini import GeminiProvider  # noqa: PLC0415
        return GeminiProvider()
    if name == "ollama":
        from .ollama import OllamaProvider  # noqa: PLC0415
        return OllamaProvider()
    raise AssertionError("unreachable")
