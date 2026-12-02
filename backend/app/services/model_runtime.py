"""Coordinate the laptop's 4 GB GPU between Florence-2 and the local LLM.

Only one heavy model is kept loaded at a time. Florence-2 registers itself when
it loads; before the analyst agent talks to Ollama it calls
`unload_vision_models()` so the vision model releases VRAM first.
"""

import logging
import threading
from typing import Protocol

logger = logging.getLogger(__name__)

_lock = threading.RLock()
_vision_providers: list["UnloadableVisionModel"] = []


class UnloadableVisionModel(Protocol):
    name: str

    @property
    def is_loaded(self) -> bool: ...

    def unload(self) -> None: ...


def register_vision_model(provider: UnloadableVisionModel) -> None:
    with _lock:
        if provider not in _vision_providers:
            _vision_providers.append(provider)


def unregister_vision_model(provider: UnloadableVisionModel) -> None:
    with _lock:
        if provider in _vision_providers:
            _vision_providers.remove(provider)


def unload_vision_models() -> list[str]:
    """Unload every registered vision model; returns what was released."""
    released: list[str] = []
    with _lock:
        for provider in list(_vision_providers):
            try:
                if provider.is_loaded:
                    provider.unload()
                    released.append(provider.name)
            except Exception:  # noqa: BLE001 - unloading must never break a query
                logger.exception("Failed to unload vision model %s", provider.name)
    if released:
        logger.info("Released GPU vision model(s) before LLM query: %s", ", ".join(released))
    return released
