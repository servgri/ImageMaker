"""Hugging Face Inference Providers and Spaces helpers."""

from __future__ import annotations

import io
import logging
import zipfile
from pathlib import Path
from typing import Any, Optional, Union

import requests
from PIL import Image

logger = logging.getLogger(__name__)

PathLike = Union[str, Path]


def require_token(token: Optional[str]) -> str:
    if not token:
        raise RuntimeError(
            "HF_TOKEN не задан. Создайте токен на https://huggingface.co/settings/tokens"
        )
    return token


def get_inference_client(token: Optional[str] = None, provider: str = "auto") -> Any:
    from huggingface_hub import InferenceClient

    kwargs: dict[str, Any] = {"token": require_token(token)}
    if provider and provider != "auto":
        kwargs["provider"] = provider
    return InferenceClient(**kwargs)


def load_image(path: PathLike) -> Image.Image:
    return Image.open(path).convert("RGB")


def load_mask(path: PathLike, size: tuple[int, int]) -> Image.Image:
    mask = Image.open(path).convert("L")
    if mask.size != size:
        mask = mask.resize(size, Image.Resampling.NEAREST)
    return mask


def mask_bbox(mask: Image.Image, pad: float = 0.08) -> Optional[tuple[int, int, int, int]]:
    binary = mask.point(lambda pixel: 255 if pixel > 16 else 0)
    bbox = binary.getbbox()
    if bbox is None:
        return None
    x0, y0, x1, y1 = bbox
    width, height = mask.size
    pad_x = int((x1 - x0) * pad) + 4
    pad_y = int((y1 - y0) * pad) + 4
    return (
        max(0, x0 - pad_x),
        max(0, y0 - pad_y),
        min(width, x1 + pad_x),
        min(height, y1 + pad_y),
    )


def crop_by_mask(
    image: Image.Image,
    mask: Image.Image,
    pad: float = 0.08,
) -> tuple[Image.Image, tuple[int, int, int, int]]:
    bbox = mask_bbox(mask, pad=pad)
    if bbox is None:
        return image, (0, 0, image.width, image.height)
    return image.crop(bbox), bbox


def blend_masked(original: Image.Image, edited: Image.Image, mask: Image.Image) -> Image.Image:
    if edited.size != original.size:
        edited = edited.resize(original.size, Image.Resampling.LANCZOS)
    if mask.size != original.size:
        mask = mask.resize(original.size, Image.Resampling.NEAREST)
    return Image.composite(edited.convert("RGB"), original.convert("RGB"), mask)


def image_to_bytes(image: Image.Image, fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    image.save(buf, format=fmt)
    return buf.getvalue()


def save_image(image: Image.Image, output_path: PathLike) -> str:
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if image.mode == "RGBA":
        image.save(dest, format="PNG")
    else:
        image.convert("RGB").save(dest, format="PNG")
    return str(dest)


def text_to_image(
    client: Any,
    prompt: str,
    *,
    model: str,
    negative_prompt: str = "",
    width: int = 1024,
    height: int = 1024,
    seed: Optional[int] = None,
) -> Image.Image:
    kwargs: dict[str, Any] = {
        "prompt": prompt,
        "model": model,
        "width": width,
        "height": height,
    }
    if negative_prompt:
        kwargs["negative_prompt"] = negative_prompt
    if seed is not None:
        kwargs["seed"] = seed
    result = client.text_to_image(**kwargs)
    if not isinstance(result, Image.Image):
        raise RuntimeError("Hugging Face не вернул изображение")
    return result


def call_image_to_image(
    client: Any,
    image: Image.Image,
    prompt: str,
    *,
    model: str,
    negative_prompt: str = "",
    num_inference_steps: int = 28,
    guidance_scale: float = 7.5,
    target_size: Optional[dict[str, int]] = None,
) -> Image.Image:
    kwargs: dict[str, Any] = {
        "image": image,
        "prompt": prompt or None,
        "model": model,
        "num_inference_steps": num_inference_steps,
        "guidance_scale": guidance_scale,
    }
    if negative_prompt:
        kwargs["negative_prompt"] = negative_prompt
    if target_size:
        kwargs["target_size"] = target_size
    result = client.image_to_image(**kwargs)
    if not isinstance(result, Image.Image):
        raise RuntimeError("Hugging Face не вернул изображение")
    return result


def call_image_edit_space(
    image: Image.Image,
    prompt: str,
    *,
    space_id: str,
    token: Optional[str],
    num_inference_steps: int = 8,
    guidance_scale: float = 1.0,
    rewrite_prompt: bool = True,
) -> Image.Image:
    import tempfile

    from gradio_client import Client, handle_file

    tmp_path: Optional[Path] = None
    try:
        handle = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
        tmp_path = Path(handle.name)
        handle.close()
        image.convert("RGB").save(tmp_path)
        client = Client(space_id, token=token or None, verbose=False)
        result = client.predict(
            handle_file(str(tmp_path)),
            prompt or "edit the image",
            0,
            True,
            float(guidance_scale),
            float(num_inference_steps),
            bool(rewrite_prompt),
            api_name="/infer",
        )
        return _gradio_image_result(result)
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                logger.debug("Could not remove temp edit file %s", tmp_path)


def call_inpaint(
    client: Any,
    image: Image.Image,
    mask: Image.Image,
    prompt: str,
    *,
    model: str,
    negative_prompt: str = "",
    num_inference_steps: int = 28,
    guidance_scale: float = 7.5,
    space_id: str = "",
    token: Optional[str] = None,
) -> Image.Image:
    text = prompt or "seamless background, fill the masked area naturally"
    if space_id:
        try:
            edited = call_image_edit_space(
                image,
                text,
                space_id=space_id,
                token=token,
                num_inference_steps=min(num_inference_steps, 8),
                guidance_scale=1.0,
            )
            return blend_masked(image, edited, mask)
        except Exception as space_exc:
            logger.warning("HF Space inpaint failed: %s", space_exc)
            if client is None:
                raise
    if client is None:
        raise RuntimeError("Нет клиента Hugging Face для inpaint")
    edited = call_image_to_image(
        client,
        image,
        text,
        model=model,
        negative_prompt=negative_prompt,
        num_inference_steps=num_inference_steps,
        guidance_scale=guidance_scale,
    )
    return blend_masked(image, edited, mask)


def call_upscale(
    client: Any,
    image: Image.Image,
    *,
    model: str,
    scale: int = 4,
    max_side: int = 2048,
) -> Image.Image:
    width, height = image.size
    ratio = min(scale, max_side / max(width, height))
    target_w = max(64, int(width * ratio))
    target_h = max(64, int(height * ratio))
    target_w -= target_w % 8
    target_h -= target_h % 8
    prompt = "high quality detailed photograph, sharp, clean"
    try:
        return call_image_to_image(
            client,
            image,
            prompt,
            model=model,
            num_inference_steps=20,
            guidance_scale=5.0,
            target_size={"width": target_w, "height": target_h},
        )
    except Exception as exc:
        logger.warning("Upscale with target_size failed (%s); retry without size", exc)
        result = call_image_to_image(
            client,
            image,
            prompt,
            model=model,
            num_inference_steps=20,
            guidance_scale=5.0,
        )
        if result.size[0] < target_w or result.size[1] < target_h:
            result = result.resize((target_w, target_h), Image.Resampling.LANCZOS)
        return result


def remove_background(
    image: Image.Image,
    *,
    token: Optional[str],
    model: str,
    space_id: str = "",
) -> Image.Image:
    token_value = require_token(token)
    png_bytes = image_to_bytes(image.convert("RGB"), "PNG")
    last_error: Optional[Exception] = None

    endpoints = (
        f"https://router.huggingface.co/hf-inference/models/{model}",
        f"https://api-inference.huggingface.co/models/{model}",
    )
    headers = {"Authorization": f"Bearer {token_value}"}
    for url in endpoints:
        try:
            response = requests.post(
                url,
                headers={**headers, "Content-Type": "image/png"},
                data=png_bytes,
                timeout=180,
            )
            if response.status_code >= 400:
                logger.info("HF bg endpoint %s: %s", url, response.status_code)
                last_error = RuntimeError(response.text[:400])
                continue
            result = Image.open(io.BytesIO(response.content))
            return _ensure_rgba(result)
        except Exception as exc:
            last_error = exc
            logger.info("HF bg HTTP failed (%s): %s", url, exc)

    if space_id:
        try:
            return _remove_background_space(image, space_id=space_id, token=token_value)
        except Exception as exc:
            last_error = exc
            logger.warning("HF bg Space failed: %s", exc)

    if last_error:
        raise RuntimeError(f"Не удалось удалить фон: {last_error}") from last_error
    raise RuntimeError("Не удалось удалить фон")


def _remove_background_space(image: Image.Image, *, space_id: str, token: str) -> Image.Image:
    import tempfile

    from gradio_client import Client, handle_file

    handle = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    tmp = Path(handle.name)
    handle.close()
    image.convert("RGB").save(tmp)
    try:
        client = Client(space_id, token=token, verbose=False)
        named_endpoints = _gradio_named_endpoints(client)
        api_names = _background_api_names(named_endpoints)
        last_exc: Optional[Exception] = None
        for api_name in api_names:
            try:
                result = client.predict(handle_file(str(tmp)), api_name=api_name)
                return _ensure_rgba(_gradio_image_result(result, keep_alpha=True))
            except Exception as predict_exc:
                last_exc = predict_exc
                logger.warning("HF bg Space %s failed: %s", api_name, predict_exc)
        if last_exc is not None:
            raise last_exc
        raise RuntimeError("Gradio Space не вернул изображение")
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            logger.debug("Could not remove temp bg file")


def _gradio_named_endpoints(client: Any) -> list[str]:
    try:
        api_info = client.view_api(return_format="dict") or {}
        return list((api_info.get("named_endpoints") or {}).keys())
    except Exception as exc:
        logger.debug("Gradio view_api failed: %s", exc)
        return []


def _background_api_names(named_endpoints: list[str]) -> list[str]:
    preferred = ("/png", "/image", "/predict")
    available = [name for name in preferred if name in named_endpoints]
    if available:
        return available
    return list(preferred)


def _ensure_rgba(image: Image.Image) -> Image.Image:
    if image.mode == "RGBA":
        return image
    if image.mode == "LA":
        return image.convert("RGBA")
    rgb = image.convert("RGB")
    alpha = Image.new("L", rgb.size, 255)
    rgb.putalpha(alpha)
    return rgb


def _open_gradio_item(item: Any, keep_alpha: bool) -> Optional[Image.Image]:
    if isinstance(item, Image.Image):
        return item if keep_alpha else item.convert("RGB")
    if isinstance(item, dict):
        path = item.get("path") or item.get("name")
        if path:
            opened = Image.open(path)
            return opened if keep_alpha else opened.convert("RGB")
        url = item.get("url")
        if url and str(url).startswith("data:"):
            import base64

            _header, b64 = str(url).split(",", 1)
            opened = Image.open(io.BytesIO(base64.b64decode(b64)))
            return opened if keep_alpha else opened.convert("RGB")
    if isinstance(item, (str, Path)) and Path(item).exists():
        opened = Image.open(item)
        return opened if keep_alpha else opened.convert("RGB")
    return None


def _gradio_image_result(result: Any, keep_alpha: bool = False) -> Image.Image:
    items = list(result) if isinstance(result, (list, tuple)) else [result]
    opened: list[Image.Image] = []
    for item in items:
        image = _open_gradio_item(item, keep_alpha=keep_alpha)
        if image is not None:
            opened.append(image)
    if not opened:
        raise RuntimeError(f"Неожиданный ответ Gradio: {type(result)!r}")
    if keep_alpha:
        for image in opened:
            if image.mode in {"RGBA", "LA"}:
                return image
        return opened[-1]
    return opened[0]


def _as_handle_file(item: Any) -> Any:
    from gradio_client import handle_file

    if isinstance(item, dict):
        path = item.get("path") or item.get("name")
        if path:
            return handle_file(str(path))
    if isinstance(item, (str, Path)) and Path(str(item)).exists():
        return handle_file(str(item))
    return item


def _exc_text(exc: BaseException) -> str:
    return (str(exc) or type(exc).__name__).strip()


def _is_transient_space_error(exc: BaseException) -> bool:
    name = type(exc).__name__
    text = _exc_text(exc)
    if "ZeroGPU quota" in text:
        return False
    return name in {
        "CancelledError",
        "ConnectError",
        "ReadError",
        "RemoteProtocolError",
        "ConnectTimeout",
        "ReadTimeout",
    } or "UNEXPECTED_EOF" in text or "EOF occurred" in text


def _raise_space_error(exc: BaseException, space_id: str) -> None:
    text = _exc_text(exc)
    if "ZeroGPU quota" in text:
        raise RuntimeError(
            f"Space {space_id}: закончилась квота ZeroGPU. Повторите позже или оформите Hugging Face PRO."
        ) from exc
    if type(exc).__name__ == "CancelledError" or "UNEXPECTED_EOF" in text or "EOF occurred" in text:
        raise RuntimeError(
            f"Space {space_id}: соединение оборвалось во время генерации mesh. Повторите попытку."
        ) from exc
    raise RuntimeError(f"Space {space_id}: {text}") from exc


def call_image_to_3d_space(
    image_path: PathLike,
    *,
    space_id: str,
    token: Optional[str],
    output_dir: Path,
    remove_background: bool = True,
) -> dict[str, str]:
    from gradio_client import Client, handle_file

    output_dir.mkdir(parents=True, exist_ok=True)
    image_handle = handle_file(str(image_path))
    client = Client(space_id, token=require_token(token), verbose=False)
    named = _gradio_named_endpoints(client)
    if "/preprocess" in named and "/generate" in named:
        token_value = require_token(token)
        last_exc: Optional[Exception] = None
        for attempt in range(1, 4):
            try:
                if attempt > 1:
                    client = Client(space_id, token=token_value, verbose=False)
                    image_handle = handle_file(str(image_path))
                processed = client.predict(
                    image_handle,
                    bool(remove_background),
                    0.85,
                    api_name="/preprocess",
                )
                result = client.predict(
                    _as_handle_file(processed),
                    256,
                    api_name="/generate",
                )
                return _materialize_3d_result(result, output_dir)
            except Exception as exc:
                last_exc = exc
                if not _is_transient_space_error(exc) or attempt == 3:
                    _raise_space_error(exc, space_id)
                logger.warning("3D attempt %s failed (%s); retry", attempt, _exc_text(exc))
        if last_exc is not None:
            _raise_space_error(last_exc, space_id)
        raise RuntimeError(f"Space {space_id} не вернул mesh")
    if "/predict" in named:
        result = client.predict(
            image_handle,
            bool(remove_background),
            0.85,
            api_name="/predict",
        )
        return _materialize_3d_result(result, output_dir)
    raise RuntimeError(
        f"Space {space_id} не имеет /preprocess+/generate или /predict. Доступно: {named}"
    )


def call_image_to_3d_endpoint(
    image_path: PathLike,
    *,
    endpoint_url: str,
    token: Optional[str],
    output_dir: Path,
) -> dict[str, str]:
    output_dir.mkdir(parents=True, exist_ok=True)
    headers = {"Authorization": f"Bearer {require_token(token)}"}
    with open(image_path, "rb") as handle:
        response = requests.post(endpoint_url, headers=headers, files={"image": handle}, timeout=600)
    response.raise_for_status()
    content_type = (response.headers.get("content-type") or "").lower()
    if "gltf" in content_type or "model" in content_type:
        glb_path = output_dir / "mesh.glb"
        glb_path.write_bytes(response.content)
        return {"glb": str(glb_path)}
    return _materialize_3d_result(response.content, output_dir)


def _materialize_3d_result(result: Any, output_dir: Path) -> dict[str, str]:
    paths: dict[str, str] = {}
    candidates = result if isinstance(result, (list, tuple)) else [result]
    for item in candidates:
        if item is None:
            continue
        if isinstance(item, (bytes, bytearray)):
            data = bytes(item)
            if data[:2] == b"PK":
                _extract_zip_mesh(data, output_dir, paths)
            else:
                glb = output_dir / "mesh.glb"
                glb.write_bytes(data)
                paths["glb"] = str(glb)
            continue
        if isinstance(item, dict):
            raw_path = item.get("path") or item.get("name")
            path = Path(str(raw_path)) if raw_path else Path()
        else:
            path = Path(str(item))
        if not path.exists():
            continue
        suffix = path.suffix.lower()
        if suffix == ".zip":
            _extract_zip_mesh(path.read_bytes(), output_dir, paths)
        elif suffix in {".glb", ".gltf", ".obj", ".fbx", ".ply"}:
            dest = output_dir / f"mesh{suffix}"
            dest.write_bytes(path.read_bytes())
            key = suffix.lstrip(".")
            paths[key] = str(dest)
    if not paths:
        raise RuntimeError(
            "Image-to-3D Space не вернул mesh. Проверьте MODEL_I23D_SPACE."
        )
    return paths


def _extract_zip_mesh(data: bytes, output_dir: Path, paths: dict[str, str]) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            lower = name.lower()
            if lower.endswith((".glb", ".gltf", ".obj", ".fbx", ".ply")):
                target = output_dir / Path(name).name
                target.write_bytes(archive.read(name))
                key = target.suffix.lstrip(".").lower()
                paths[key] = str(target)
