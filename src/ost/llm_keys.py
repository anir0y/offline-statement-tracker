"""LLM credentials store.

Reads / writes `config/llm.conf` (git-ignored), reflects values into
`os.environ` so the existing provider code (which reads env vars) keeps
working unchanged.

Precedence on boot:
    env var (12-factor) > config/llm.conf > built-in defaults

When the user saves a key from the Settings page, the new value:
1. Writes to config/llm.conf (file perms 0600).
2. Overwrites os.environ[KEY] so the running process picks it up
   without a restart.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import yaml


# (provider name, env-var name that the corresponding *Provider* reads)
ENV_FIELDS: dict[str, dict[str, str]] = {
    "claude": {
        "api_key": "ANTHROPIC_API_KEY",
        "model": "OST_CLAUDE_MODEL",
    },
    "gemini": {
        "api_key": "GOOGLE_API_KEY",       # GEMINI_API_KEY is also accepted on the read side
        "model": "OST_GEMINI_MODEL",
    },
    "ollama": {
        "host": "OLLAMA_HOST",
        "model": "OST_OLLAMA_MODEL",
    },
}

DEFAULT_MODELS = {
    "claude": "claude-sonnet-4-6",
    "gemini": "gemini-2.5-pro",
    "ollama": "llama3.1:8b",
}

DEFAULT_OLLAMA_HOST = "http://localhost:11434"

ALL_PROVIDERS = tuple(ENV_FIELDS.keys())


@dataclass
class LLMConfig:
    default_provider: str = "claude"
    providers: dict[str, dict[str, str]] = field(default_factory=dict)

    def provider_value(self, provider: str, field_name: str) -> str | None:
        return (self.providers.get(provider) or {}).get(field_name)

    def is_configured(self, provider: str) -> bool:
        """A provider counts as configured if all its REQUIRED creds are present."""
        if provider == "ollama":
            return True  # local provider; works against the default host
        return bool(self.provider_value(provider, "api_key"))


# ---------------------------------------------------------------------------
# Load / save
# ---------------------------------------------------------------------------

def load(path: Path) -> LLMConfig:
    if not Path(path).exists():
        return LLMConfig()
    data = yaml.safe_load(Path(path).read_text()) or {}
    return LLMConfig(
        default_provider=str(data.get("default_provider") or "claude"),
        providers={k: dict(v or {}) for k, v in (data.get("providers") or {}).items()},
    )


def save(path: Path, conf: LLMConfig) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(yaml.safe_dump(
        {
            "default_provider": conf.default_provider,
            "providers": conf.providers,
        },
        sort_keys=False,
        allow_unicode=True,
    ))
    try:
        os.chmod(path, 0o600)  # owner read/write only
    except OSError:
        pass


def upsert_provider(
    conf: LLMConfig,
    provider: str,
    *,
    api_key: str | None = None,
    model: str | None = None,
    host: str | None = None,
) -> LLMConfig:
    """Return a new config with the provider's fields updated. None values are skipped."""
    new_providers = {k: dict(v) for k, v in conf.providers.items()}
    section = dict(new_providers.get(provider, {}))
    if api_key is not None:
        if api_key:
            section["api_key"] = api_key
        else:
            section.pop("api_key", None)
    if model is not None:
        if model:
            section["model"] = model
        else:
            section.pop("model", None)
    if host is not None:
        if host:
            section["host"] = host
        else:
            section.pop("host", None)
    new_providers[provider] = section
    return LLMConfig(default_provider=conf.default_provider, providers=new_providers)


# ---------------------------------------------------------------------------
# os.environ glue
# ---------------------------------------------------------------------------

def apply_to_env(conf: LLMConfig, *, overwrite: bool = False) -> None:
    """Reflect llm.conf values into os.environ.

    overwrite=False (default) means existing env vars win (12-factor friendly).
    Use overwrite=True after the user saves a key in the UI so the running
    process actually picks up the new value.
    """
    for provider, fields in ENV_FIELDS.items():
        for fld, env_name in fields.items():
            value = conf.provider_value(provider, fld)
            if not value:
                continue
            if overwrite or not os.environ.get(env_name):
                os.environ[env_name] = value
    if conf.default_provider:
        if overwrite or not os.environ.get("OST_LLM_PROVIDER"):
            os.environ["OST_LLM_PROVIDER"] = conf.default_provider


def status(conf: LLMConfig) -> dict[str, dict[str, str | bool]]:
    """Per-provider status snapshot for the UI.

    Returns: {provider: {configured: bool, source: 'env'|'file'|None, model: str}}
    """
    out: dict[str, dict[str, str | bool]] = {}
    for provider, fields in ENV_FIELDS.items():
        env_key_name = fields.get("api_key") if provider != "ollama" else fields.get("host")
        env_val = os.environ.get(env_key_name) if env_key_name else None
        file_val = conf.provider_value(provider, "api_key" if provider != "ollama" else "host")

        if env_val and (file_val != env_val):
            source = "env"
            configured = True
        elif file_val:
            source = "file"
            configured = True
        elif provider == "ollama":
            source = "default"
            configured = True
        else:
            source = None
            configured = False
        model_env = os.environ.get(fields["model"]) if "model" in fields else None
        model_file = conf.provider_value(provider, "model")
        model = model_env or model_file or DEFAULT_MODELS.get(provider, "")
        out[provider] = {
            "configured": configured,
            "source": source or "missing",
            "model": model,
        }
    return out


def configured_providers(conf: LLMConfig) -> list[str]:
    """Providers that have a usable credential right now (file OR env), in display order."""
    s = status(conf)
    return [p for p in ALL_PROVIDERS if s[p]["configured"]]
