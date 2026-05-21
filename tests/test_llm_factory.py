import os

import pytest

from ost.llm._jsonparse import parse_json_array
from ost.llm.factory import PROVIDER_NAMES, get_provider


def test_unknown_provider_raises():
    with pytest.raises(ValueError):
        get_provider("nonexistent")


def test_provider_names_complete():
    assert set(PROVIDER_NAMES) == {"gemini", "claude", "ollama"}


def test_ollama_constructs_without_key(monkeypatch):
    monkeypatch.setenv("OST_LLM_PROVIDER", "ollama")
    p = get_provider()
    assert p.name == "ollama"


def test_gemini_requires_key(monkeypatch):
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="GOOGLE_API_KEY"):
        get_provider("gemini")


def test_claude_requires_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="ANTHROPIC_API_KEY"):
        get_provider("claude")




def test_parse_json_array_strips_fences():
    text = "```json\n[{\"x\": 1}, {\"y\": 2}]\n```\nextra trailing text"
    out = parse_json_array(text)
    assert out == [{"x": 1}, {"y": 2}]


def test_parse_json_array_handles_garbage():
    assert parse_json_array("no json here") == []
    assert parse_json_array("") == []
    assert parse_json_array("[malformed") == []
