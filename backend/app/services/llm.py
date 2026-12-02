"""Local-first LLM access through Ollama, with a deterministic fallback path.

No paid API is used. The model is never loaded at application start: each query
probes Ollama with a short timeout, unloads any loaded vision model first, and
falls back to template answers when Ollama or the configured model is missing.
"""

import logging
import time
from dataclasses import dataclass
from typing import Any, Literal

import httpx

from app.core.config import Settings
from app.core.config import settings as default_settings
from app.services.model_runtime import unload_vision_models

logger = logging.getLogger(__name__)

_PROBE_TTL_SECONDS = 15.0
_probe_cache: dict[tuple[str, str], tuple[float, "LLMStatus"]] = {}


class LLMUnavailable(RuntimeError):
    """Raised when the local model cannot be reached or used."""


@dataclass(slots=True)
class LLMStatus:
    available: bool
    model: str
    base_url: str
    reason: str | None = None


def _configured_mode(cfg: Settings, override: str | None) -> str:
    mode = (override or cfg.agent_llm_mode or "auto").strip().lower()
    return mode if mode in {"auto", "ollama", "template"} else "auto"


def probe_ollama(cfg: Settings | None = None, *, use_cache: bool = True) -> LLMStatus:
    cfg = cfg or default_settings
    key = (cfg.ollama_base_url.rstrip("/"), cfg.ollama_model)
    now = time.monotonic()
    if use_cache and key in _probe_cache:
        checked_at, status = _probe_cache[key]
        if now - checked_at < _PROBE_TTL_SECONDS:
            return status

    base_url = cfg.ollama_base_url.rstrip("/")
    status: LLMStatus
    try:
        with httpx.Client(timeout=cfg.llm_probe_timeout_seconds) as client:
            response = client.get(f"{base_url}/api/tags")
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:  # noqa: BLE001 - any failure means fallback, never a request error
        status = LLMStatus(
            available=False,
            model=cfg.ollama_model,
            base_url=base_url,
            reason=f"Ollama is not reachable at {base_url}: {type(exc).__name__}",
        )
    else:
        names = {
            str(model.get("name") or model.get("model") or "")
            for model in payload.get("models", [])
            if isinstance(model, dict)
        }
        wanted = cfg.ollama_model
        family = wanted.split(":")[0]
        present = wanted in names or any(
            name == family or name.startswith(f"{family}:") for name in names
        )
        if present:
            status = LLMStatus(available=True, model=wanted, base_url=base_url)
        elif not names:
            status = LLMStatus(
                available=False,
                model=wanted,
                base_url=base_url,
                reason=(
                    "Ollama is running but has no downloaded models; "
                    f"run: ollama pull {wanted}"
                ),
            )
        else:
            status = LLMStatus(
                available=False,
                model=wanted,
                base_url=base_url,
                reason=(
                    f"Model '{wanted}' is not installed in Ollama "
                    f"(available: {', '.join(sorted(names))}); run: ollama pull {wanted}"
                ),
            )

    if use_cache:
        _probe_cache[key] = (now, status)
    return status


def clear_probe_cache() -> None:
    _probe_cache.clear()


def generate(
    messages: list[dict[str, str]],
    *,
    cfg: Settings | None = None,
    temperature: float = 0.1,
    max_tokens: int = 500,
    keep_alive: str = "2m",
) -> str:
    """Call Ollama's chat endpoint and return the assistant text."""
    cfg = cfg or default_settings
    status = probe_ollama(cfg)
    if not status.available:
        raise LLMUnavailable(status.reason or "Ollama is unavailable")

    unload_vision_models()

    payload: dict[str, Any] = {
        "model": cfg.ollama_model,
        "messages": messages,
        "stream": False,
        "keep_alive": keep_alive,
        "options": {"temperature": temperature, "num_predict": max_tokens},
    }
    try:
        with httpx.Client(timeout=cfg.ollama_timeout_seconds) as client:
            response = client.post(f"{status.base_url}/api/chat", json=payload)
            response.raise_for_status()
            body = response.json()
    except Exception as exc:  # noqa: BLE001
        raise LLMUnavailable(f"Ollama chat request failed: {type(exc).__name__}") from exc

    content = (body.get("message") or {}).get("content") if isinstance(body, dict) else None
    if not isinstance(content, str) or not content.strip():
        raise LLMUnavailable("Ollama returned an empty completion")
    return content.strip()


def resolve_generation(
    cfg: Settings | None, override: Literal["auto", "ollama", "template"] | None
) -> tuple[str, LLMStatus]:
    """Return the effective mode and probe status for this request."""
    cfg = cfg or default_settings
    mode = _configured_mode(cfg, override)
    status = probe_ollama(cfg)
    if mode == "template":
        reason = "LLM disabled by request (template mode)"
        return "template", LLMStatus(status.available, status.model, status.base_url, reason)
    if mode == "ollama" and not status.available:
        return "template", status
    return ("llm" if status.available else "template"), status
