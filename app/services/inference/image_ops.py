"""Task runners: OpenRouter first when configured, Hugging Face otherwise."""

from __future__ import annotations

import logging
from typing import Any, Callable, Optional

from PIL import Image

from app.services.inference import hf_client
from app.services.inference.openrouter_client import OpenRouterClient

logger = logging.getLogger(__name__)

ProgressCb = Callable[[float, str], None]


def _cb(progress_callback: Optional[ProgressCb], value: float, message: str) -> None:
    if progress_callback:
        progress_callback(value, message)


def generate_image(
    *,
    prompt: str,
    backend: str,
    openrouter: Optional[OpenRouterClient],
    hf: Any,
    openrouter_model: str,
    hf_model: str,
    width: int = 1024,
    height: int = 1024,
    seed: Optional[int] = None,
    negative_prompt: str = "",
    progress_callback: Optional[ProgressCb] = None,
) -> Image.Image:
    _cb(progress_callback, 0.2, "Генерирую изображение...")
    if backend == "openrouter" and openrouter is not None:
        try:
            return openrouter.generate_image(
                prompt,
                model=openrouter_model,
                width=width,
                height=height,
                seed=seed,
                negative_prompt=negative_prompt,
            )
        except Exception as exc:
            logger.warning("OpenRouter t2i failed (%s); trying Hugging Face", exc)
            if hf is None:
                raise
            _cb(progress_callback, 0.35, "OpenRouter недоступен, переключаюсь на Hugging Face...")
    if hf is None:
        raise RuntimeError("Нет API-ключа OpenRouter или Hugging Face для генерации")
    return hf_client.text_to_image(
        hf,
        prompt,
        model=hf_model,
        negative_prompt=negative_prompt,
        width=width,
        height=height,
        seed=seed,
    )


def edit_image(
    *,
    image_path: str,
    prompt: str,
    backend: str,
    openrouter: Optional[OpenRouterClient],
    hf: Any,
    openrouter_model: str,
    hf_model: str,
    space_id: str = "",
    token: Optional[str] = None,
    mask_path: Optional[str] = None,
    negative_prompt: str = "",
    steps: int = 28,
    guidance_scale: float = 7.5,
    seed: Optional[int] = None,
    progress_callback: Optional[ProgressCb] = None,
) -> Image.Image:
    from pathlib import Path

    _cb(progress_callback, 0.15, "Загружаю исходное фото...")
    image = hf_client.load_image(image_path)
    text = prompt or "edit the image"
    if negative_prompt:
        text = f"{text}. Avoid: {negative_prompt}"

    if mask_path and Path(mask_path).exists():
        mask = hf_client.load_mask(mask_path, image.size)
        text = f"{text}. Apply the change only in the masked (white) region, keep the rest unchanged."

        if backend == "openrouter" and openrouter is not None:
            try:
                _cb(progress_callback, 0.35, "Правим область через OpenRouter...")
                edited = openrouter.edit_image(image, text, model=openrouter_model, seed=seed)
                return hf_client.blend_masked(image, edited, mask)
            except Exception as exc:
                logger.warning("OpenRouter masked edit failed (%s); trying Hugging Face", exc)
                _cb(progress_callback, 0.4, "OpenRouter недоступен, переключаюсь на Hugging Face...")

        _cb(progress_callback, 0.35, "Правим область через Hugging Face...")
        return hf_client.call_inpaint(
            hf,
            image,
            mask,
            prompt=text,
            model=hf_model,
            negative_prompt=negative_prompt,
            num_inference_steps=steps,
            guidance_scale=guidance_scale,
            space_id=space_id,
            token=token,
        )

    if backend == "openrouter" and openrouter is not None:
        try:
            _cb(progress_callback, 0.35, "Правим фото через OpenRouter...")
            return openrouter.edit_image(image, text, model=openrouter_model, seed=seed)
        except Exception as exc:
            logger.warning("OpenRouter edit failed (%s); trying Hugging Face", exc)
            _cb(progress_callback, 0.4, "OpenRouter недоступен, переключаюсь на Hugging Face...")

    if space_id:
        _cb(progress_callback, 0.4, "Правим фото через HF Space...")
        try:
            return hf_client.call_image_edit_space(
                image,
                text,
                space_id=space_id,
                token=token,
                num_inference_steps=min(steps, 8),
                guidance_scale=1.0,
            )
        except Exception as space_exc:
            logger.warning("HF Space edit failed: %s", space_exc)
            if hf is None:
                raise
    if hf is None:
        raise RuntimeError("Нет API для коррекции изображения")
    _cb(progress_callback, 0.45, "Правим фото через Hugging Face...")
    return hf_client.call_image_to_image(
        hf,
        image,
        prompt=text,
        model=hf_model,
        negative_prompt=negative_prompt,
        num_inference_steps=steps,
        guidance_scale=guidance_scale,
    )


def inpaint_image(
    *,
    image_path: str,
    mask_path: Optional[str],
    task: str,
    prompt: str,
    backend: str,
    openrouter: Optional[OpenRouterClient],
    hf: Any,
    openrouter_model: str,
    hf_model: str,
    space_id: str = "",
    token: Optional[str] = None,
    steps: int = 28,
    guidance_scale: float = 7.5,
    seed: Optional[int] = None,
    progress_callback: Optional[ProgressCb] = None,
) -> Image.Image:
    from pathlib import Path

    image = hf_client.load_image(image_path)
    if task == "watermark":
        default = (
            "Remove all watermarks, logos, stamps and overlay text. "
            "Keep the rest of the photo unchanged, photorealistic."
        )
        _cb(progress_callback, 0.25, "Убираю водяной знак...")
    else:
        default = "Remove the selected object and fill the area with a natural background."
        _cb(progress_callback, 0.25, "Удаляю объект...")
    text = (prompt or "").strip() or default

    has_mask = bool(mask_path and Path(mask_path).exists())
    if task != "watermark" and not has_mask:
        raise ValueError("Для удаления объекта нужна маска")

    if has_mask:
        mask = hf_client.load_mask(mask_path, image.size)  # type: ignore[arg-type]
        if backend == "openrouter" and openrouter is not None:
            try:
                edited = openrouter.edit_image(
                    image,
                    f"{text} The white mask region must be removed and reconstructed.",
                    model=openrouter_model,
                    seed=seed,
                )
                return hf_client.blend_masked(image, edited, mask)
            except Exception as exc:
                logger.warning("OpenRouter inpaint failed (%s)", exc)
        return hf_client.call_inpaint(
            hf,
            image,
            mask,
            prompt=text,
            model=hf_model,
            num_inference_steps=steps,
            guidance_scale=guidance_scale,
            space_id=space_id,
            token=token,
        )

    if backend == "openrouter" and openrouter is not None:
        try:
            return openrouter.edit_image(image, text, model=openrouter_model, seed=seed)
        except Exception as exc:
            logger.warning("OpenRouter watermark failed (%s)", exc)
    if space_id:
        try:
            return hf_client.call_image_edit_space(
                image,
                text,
                space_id=space_id,
                token=token,
                num_inference_steps=min(steps, 8),
                guidance_scale=1.0,
            )
        except Exception as space_exc:
            logger.warning("HF Space watermark failed: %s", space_exc)
    if hf is None:
        raise RuntimeError("Нет API для удаления водяного знака")
    return hf_client.call_image_to_image(
        hf,
        image,
        prompt=text,
        model=hf_model,
        num_inference_steps=steps,
        guidance_scale=guidance_scale,
    )


def remove_background(
    *,
    image_path: str,
    token: Optional[str],
    model: str,
    space_id: str,
    openrouter: Optional[OpenRouterClient],
    openrouter_model: str,
    backend: str = "huggingface",
    progress_callback: Optional[ProgressCb] = None,
) -> Image.Image:
    _cb(progress_callback, 0.2, "Удаляю фон...")
    image = hf_client.load_image(image_path)
    try:
        _cb(progress_callback, 0.35, "Удаляю фон через Hugging Face...")
        result = hf_client.remove_background(
            image,
            token=token,
            model=model,
            space_id=space_id,
        )
        if _has_transparency(result):
            return result
        logger.warning("HF background result has no alpha; keeping it only if OpenRouter is unavailable")
        if openrouter is None:
            return result
    except Exception as exc:
        logger.warning("HF background removal failed (%s); trying OpenRouter", exc)
        result = None
        if openrouter is None:
            raise
        _cb(progress_callback, 0.45, "Hugging Face недоступен, пробую OpenRouter...")
        edited = openrouter.edit_image(
            image,
            "Remove the background completely. Return the subject on a transparent background.",
            model=openrouter_model,
        )
        rgba = edited.convert("RGBA")
        if not _has_transparency(rgba):
            logger.warning("OpenRouter background result is fully opaque")
        return rgba
    if openrouter is None:
        return result
    try:
        _cb(progress_callback, 0.45, "Уточняю альфа-канал через OpenRouter...")
        edited = openrouter.edit_image(
            image,
            "Remove the background completely. Return the subject on a transparent background.",
            model=openrouter_model,
        )
        rgba = edited.convert("RGBA")
        if _has_transparency(rgba):
            return rgba
    except Exception as exc:
        logger.warning("OpenRouter background fallback failed (%s)", exc)
    return result


def upscale_image(
    *,
    image_path: str,
    hf: Any,
    model: str,
    scale: int = 4,
    max_side: int = 2048,
    progress_callback: Optional[ProgressCb] = None,
) -> Image.Image:
    _cb(progress_callback, 0.2, "Увеличиваю изображение...")
    image = hf_client.load_image(image_path)
    if hf is None:
        return image.resize(_scaled_size(image.size, scale, max_side), Image.Resampling.LANCZOS)
    return hf_client.call_upscale(hf, image, model=model, scale=scale, max_side=max_side)


def _scaled_size(size: tuple[int, int], scale: int, max_side: int) -> tuple[int, int]:
    width, height = size
    longest = max(width, height, 1)
    ratio = min(float(scale), float(max_side) / float(longest))
    return max(1, round(width * ratio)), max(1, round(height * ratio))


def _has_transparency(image: Image.Image) -> bool:
    if image.mode not in {"RGBA", "LA"}:
        return False
    extrema = image.getextrema()
    alpha = extrema[-1]
    return bool(alpha) and alpha[0] < 250
