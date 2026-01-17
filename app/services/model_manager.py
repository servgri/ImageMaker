import logging
from typing import Any, Optional

from flask import current_app

from app.services.inference.openrouter_client import OpenRouterClient

logger = logging.getLogger(__name__)


class ModelManager:
    """Caches OpenRouter and Hugging Face clients for the process lifetime."""

    def __init__(self) -> None:
        self._openrouter: Optional[OpenRouterClient] = None
        self._hf: Any = None
        self._hf_key: Optional[tuple[str, str]] = None

    def backend(self) -> str:
        configured = (current_app.config.get("IMAGE_BACKEND") or "auto").strip().lower()
        if configured in {"openrouter", "or"}:
            return "openrouter"
        if configured in {"huggingface", "hf"}:
            return "huggingface"
        if current_app.config.get("OPENROUTER_API_KEY"):
            return "openrouter"
        return "huggingface"

    def openrouter(self) -> Optional[OpenRouterClient]:
        key = current_app.config.get("OPENROUTER_API_KEY") or ""
        if not key:
            return None
        if self._openrouter is None:
            self._openrouter = OpenRouterClient(
                key,
                base_url=current_app.config.get("OPENROUTER_BASE_URL") or "https://openrouter.ai/api/v1",
                timeout=float(current_app.config.get("OPENROUTER_TIMEOUT") or 180),
                http_referer=current_app.config.get("OPENROUTER_HTTP_REFERER") or "",
                app_name=current_app.config.get("OPENROUTER_APP_NAME") or "ImageStudio",
            )
            logger.info("OpenRouter client ready")
        return self._openrouter

    def huggingface(self) -> Any:
        token = current_app.config.get("HF_TOKEN") or ""
        provider = current_app.config.get("HF_PROVIDER") or "auto"
        cache_key = (token, provider)
        if self._hf is not None and self._hf_key == cache_key:
            return self._hf
        if not token:
            return None
        from app.services.inference.hf_client import get_inference_client

        self._hf = get_inference_client(token=token, provider=provider)
        self._hf_key = cache_key
        logger.info("Hugging Face InferenceClient ready (provider=%s)", provider)
        return self._hf

    def unload(self) -> None:
        self._openrouter = None
        self._hf = None
        self._hf_key = None


model_manager = ModelManager()
