"""OpenRouter image generation and image editing."""

from __future__ import annotations

import base64
import io
import ipaddress
import logging
import re
import socket
from typing import Any, Optional
from urllib.parse import urlparse

import requests
from PIL import Image

logger = logging.getLogger(__name__)

_DATA_URL_RE = re.compile(r"^data:image/[\w.+-]+;base64,(.+)$", re.I)
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*]\((https?://[^)\s]+)\)")


class OpenRouterError(RuntimeError):
    pass


class OpenRouterClient:
    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = "https://openrouter.ai/api/v1",
        timeout: float = 180.0,
        http_referer: str = "",
        app_name: str = "ImageStudio",
    ) -> None:
        if not api_key:
            raise OpenRouterError("OPENROUTER_API_KEY не задан")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        if http_referer:
            self.headers["HTTP-Referer"] = http_referer
        if app_name:
            self.headers["X-Title"] = app_name

    def generate_image(
        self,
        prompt: str,
        *,
        model: str,
        width: int = 1024,
        height: int = 1024,
        seed: Optional[int] = None,
        negative_prompt: str = "",
    ) -> Image.Image:
        text = prompt.strip()
        if negative_prompt.strip():
            text = f"{text}\n\nAvoid: {negative_prompt.strip()}"
        payload: dict[str, Any] = {
            "model": model,
            "prompt": text,
            "size": f"{width}x{height}",
        }
        if seed is not None:
            payload["seed"] = seed
        try:
            data = self._post("/images", payload)
            return _image_from_images_payload(data)
        except Exception as exc:
            logger.info("OpenRouter /images unavailable (%s), using chat completions", exc)
            return self._generate_via_chat(text, model=model, seed=seed)

    def edit_image(
        self,
        image: Image.Image,
        prompt: str,
        *,
        model: str,
        seed: Optional[int] = None,
    ) -> Image.Image:
        data_url = _pil_to_data_url(image)
        payload: dict[str, Any] = {
            "model": model,
            "modalities": ["image", "text"],
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": data_url}},
                    ],
                }
            ],
        }
        if seed is not None:
            payload["seed"] = seed
        data = self._post("/chat/completions", payload)
        return _image_from_chat(data)

    def _generate_via_chat(self, prompt: str, *, model: str, seed: Optional[int]) -> Image.Image:
        payload: dict[str, Any] = {
            "model": model,
            "modalities": ["image", "text"],
            "messages": [{"role": "user", "content": prompt}],
        }
        if seed is not None:
            payload["seed"] = seed
        data = self._post("/chat/completions", payload)
        return _image_from_chat(data)

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        response = requests.post(url, headers=self.headers, json=payload, timeout=self.timeout)
        if response.status_code >= 400:
            detail = response.text[:500]
            logger.error("OpenRouter %s failed: %s %s", path, response.status_code, detail)
            raise OpenRouterError(f"OpenRouter {response.status_code}: {detail}")
        data = response.json()
        if isinstance(data, dict) and data.get("error"):
            raise OpenRouterError(str(data["error"]))
        return data


def _pil_to_data_url(image: Image.Image) -> str:
    buf = io.BytesIO()
    image.convert("RGB").save(buf, format="PNG")
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def _is_public_https(url: str) -> bool:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1"}:
        return False
    try:
        infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    except OSError:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False
    return True


def _load_image_ref(value: str) -> Image.Image:
    match = _DATA_URL_RE.match(value.strip())
    if match:
        raw = base64.b64decode(match.group(1))
        return Image.open(io.BytesIO(raw))
    if not _is_public_https(value):
        raise OpenRouterError("Модель вернула недопустимый URL изображения")
    response = requests.get(value, timeout=60, stream=True)
    response.raise_for_status()
    content_type = (response.headers.get("content-type") or "").lower()
    if content_type and not content_type.startswith("image/") and "octet-stream" not in content_type:
        raise OpenRouterError("URL не содержит изображение")
    data = response.content[: 20 * 1024 * 1024]
    return Image.open(io.BytesIO(data))


def _image_from_images_payload(data: dict[str, Any]) -> Image.Image:
    items = data.get("data") or []
    if not items:
        raise OpenRouterError("OpenRouter не вернул изображение")
    item = items[0]
    b64 = item.get("b64_json") or item.get("b64")
    if b64:
        return Image.open(io.BytesIO(base64.b64decode(b64)))
    url = item.get("url")
    if url:
        return _load_image_ref(url)
    raise OpenRouterError("OpenRouter вернул пустой ответ /images")


def _image_from_chat(data: dict[str, Any]) -> Image.Image:
    choices = data.get("choices") or []
    if not choices:
        raise OpenRouterError("OpenRouter не вернул изображение")
    message = choices[0].get("message") or {}
    for img in message.get("images") or []:
        url = ((img.get("image_url") or img.get("imageUrl") or {}).get("url"))
        if url:
            return _load_image_ref(url)
    content = message.get("content")
    if isinstance(content, list):
        for part in content:
            if not isinstance(part, dict):
                continue
            if part.get("type") in {"image_url", "image"}:
                url = (part.get("image_url") or part.get("imageUrl") or {}).get("url") or part.get("url")
                if url:
                    return _load_image_ref(url)
            if part.get("type") == "text" and part.get("text"):
                found = _image_from_markdown(str(part["text"]))
                if found:
                    return found
    if isinstance(content, str):
        found = _image_from_markdown(content)
        if found:
            return found
    raise OpenRouterError("Модель OpenRouter не вернула картинку. Проверьте OPENROUTER_T2I_MODEL / OPENROUTER_EDIT_MODEL.")


def _image_from_markdown(text: str) -> Optional[Image.Image]:
    match = _MD_IMAGE_RE.search(text)
    if not match:
        return None
    return _load_image_ref(match.group(1))
