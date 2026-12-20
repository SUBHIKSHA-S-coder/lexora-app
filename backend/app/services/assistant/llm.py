"""
app/services/assistant/llm.py
Client for the assistant's language model:
  ollama - a local model served by Ollama (https://ollama.com); documents stay on this machine
  openai - any OpenAI-compatible chat API, e.g. Groq's hosted open models (text is sent to that service)
The model only ever receives text and returns text: it has no tools and cannot change data.
"""
from __future__ import annotations

import logging
import time

import httpx

from app.config import settings

log = logging.getLogger("lexora.assistant")


class LLMUnavailable(Exception):
    """The model could not answer (not configured, not running, timed out, or bad response)."""


def enabled() -> bool:
    if settings.llm_provider == "openai":
        return bool(settings.llm_api_key)
    return settings.llm_provider == "ollama"


def model_name() -> str:
    return settings.llm_model if settings.llm_provider == "openai" else settings.ollama_model


_status_cache: dict = {"at": 0.0, "value": None}


def _ollama_models() -> set[str] | None:
    try:
        r = httpx.get(f"{settings.ollama_url.rstrip('/')}/api/tags", timeout=3)
        r.raise_for_status()
        return {m.get("name", "") for m in r.json().get("models", [])}
    except Exception:  # noqa: BLE001
        return None


def _has(names: set[str], wanted: str) -> bool:
    return wanted in names or f"{wanted}:latest" in names


def status(force: bool = False) -> dict:
    """{'mode': 'llm'|'rules', 'provider', 'model', 'available', 'detail', 'search'}; cached for 30 s."""
    from app.services.assistant import embeddings
    now = time.monotonic()
    if not force and _status_cache["value"] and now - _status_cache["at"] < 30:
        return _status_cache["value"]
    names = _ollama_models() if (settings.llm_provider == "ollama" or embeddings.enabled()) else None
    search = "keyword"
    if embeddings.enabled() and names is not None and _has(names, settings.embed_model):
        search = f"semantic ({settings.embed_model})"
    if not enabled():
        why = "LLM_API_KEY is empty" if settings.llm_provider == "openai" else "LLM_PROVIDER=none"
        value = {"mode": "rules", "provider": settings.llm_provider, "model": None, "available": False,
                 "detail": f"Language model not configured ({why})", "search": search}
    elif settings.llm_provider == "openai":
        # hosted API: assumed available; a failed call falls back to the rules and is logged
        value = {"mode": "llm", "provider": "openai", "model": settings.llm_model, "available": True,
                 "detail": f"Hosted API at {settings.llm_base_url}", "search": search}
    else:
        value = {"mode": "rules", "provider": "ollama", "model": settings.ollama_model, "available": False,
                 "detail": "", "search": search}
        if names is None:
            value["detail"] = f"Ollama is not reachable at {settings.ollama_url}"
        elif _has(names, settings.ollama_model):
            value.update(mode="llm", available=True, detail="Ready")
        else:
            value["detail"] = (f"Ollama is running but the model '{settings.ollama_model}' is not downloaded "
                               f"(run: ollama pull {settings.ollama_model})")
    _status_cache.update(at=now, value=value)
    return value


def chat(messages: list[dict], *, temperature: float = 0.2) -> str:
    """Send a chat to the model and return its reply text. Raises LLMUnavailable on any failure."""
    if not enabled():
        raise LLMUnavailable("not configured")
    try:
        if settings.llm_provider == "openai":
            r = httpx.post(f"{settings.llm_base_url.rstrip('/')}/chat/completions", timeout=settings.llm_timeout,
                           headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                           json={"model": settings.llm_model, "messages": messages, "temperature": temperature})
            r.raise_for_status()
            text = (r.json()["choices"][0]["message"].get("content") or "").strip()
        else:
            r = httpx.post(f"{settings.ollama_url.rstrip('/')}/api/chat", timeout=settings.llm_timeout, json={
                "model": settings.ollama_model, "messages": messages, "stream": False,
                "options": {"temperature": temperature, "num_ctx": 4096},
            })
            r.raise_for_status()
            text = (r.json().get("message") or {}).get("content", "").strip()
    except Exception as e:  # noqa: BLE001
        log.warning("Language model call failed: %s", e)
        _status_cache.update(at=0.0, value=None)
        raise LLMUnavailable(str(e)) from e
    if not text:
        raise LLMUnavailable("empty reply")
    return text
