import os

from ost import llm_keys


def test_load_returns_empty_when_no_file(tmp_path, monkeypatch):
    for v in ("ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    conf = llm_keys.load(tmp_path / "nonexistent.conf")
    assert conf.default_provider == "claude"
    assert conf.providers == {}
    assert llm_keys.configured_providers(conf) == ["ollama"]  # local always available


def test_roundtrip(tmp_path, monkeypatch):
    # Clear any env vars so we measure file behavior
    for v in ("ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY",
              "OST_CLAUDE_MODEL", "OST_GEMINI_MODEL", "OLLAMA_HOST", "OST_OLLAMA_MODEL",
              "OST_LLM_PROVIDER"):
        monkeypatch.delenv(v, raising=False)

    path = tmp_path / "llm.conf"
    conf = llm_keys.LLMConfig(default_provider="gemini", providers={})
    conf = llm_keys.upsert_provider(conf, "claude", api_key="sk-ant-test-key")
    conf = llm_keys.upsert_provider(conf, "gemini", api_key="AIza-test", model="gemini-1.5-flash")
    conf = llm_keys.upsert_provider(conf, "ollama", host="http://example.com:11434")
    llm_keys.save(path, conf)

    # Ensure file perms are 0600
    mode = oct(os.stat(path).st_mode & 0o777)
    assert mode == "0o600", f"expected 0o600, got {mode}"

    reloaded = llm_keys.load(path)
    assert reloaded.default_provider == "gemini"
    assert reloaded.provider_value("claude", "api_key") == "sk-ant-test-key"
    assert reloaded.provider_value("gemini", "model") == "gemini-1.5-flash"
    assert reloaded.provider_value("ollama", "host") == "http://example.com:11434"


def test_apply_to_env_does_not_overwrite_existing(monkeypatch, tmp_path):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-env")
    conf = llm_keys.LLMConfig(default_provider="claude", providers={
        "claude": {"api_key": "from-file"},
    })
    llm_keys.apply_to_env(conf, overwrite=False)
    assert os.environ["ANTHROPIC_API_KEY"] == "from-env"  # env wins


def test_apply_to_env_overwrites_when_asked(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-env")
    conf = llm_keys.LLMConfig(default_provider="claude", providers={
        "claude": {"api_key": "from-file"},
    })
    llm_keys.apply_to_env(conf, overwrite=True)
    assert os.environ["ANTHROPIC_API_KEY"] == "from-file"


def test_status_reflects_env_then_file(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "from-env-key")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    conf = llm_keys.LLMConfig(default_provider="claude", providers={
        "gemini": {"api_key": "from-file-key"},
    })
    s = llm_keys.status(conf)
    assert s["claude"]["configured"] is True
    assert s["claude"]["source"] == "env"
    assert s["gemini"]["configured"] is True
    assert s["gemini"]["source"] == "file"
    assert s["ollama"]["configured"] is True


def test_upsert_clears_field_on_empty_string():
    conf = llm_keys.LLMConfig(
        default_provider="claude",
        providers={"claude": {"api_key": "old", "model": "old-model"}},
    )
    new = llm_keys.upsert_provider(conf, "claude", api_key="")
    assert "api_key" not in new.providers["claude"]
    assert new.providers["claude"]["model"] == "old-model"


def test_configured_providers_filters_missing(monkeypatch):
    for v in ("ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(v, raising=False)
    conf = llm_keys.LLMConfig(default_provider="claude", providers={
        "claude": {"api_key": "set"},
    })
    out = llm_keys.configured_providers(conf)
    assert "claude" in out
    assert "ollama" in out  # always
    assert "gemini" not in out
