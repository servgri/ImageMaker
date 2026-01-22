"""Photo-to-3D via Hugging Face Spaces or a custom endpoint."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from PIL import Image

from app.services.inference import hf_client


def prepare_source_image(
    image_path: str,
    mask_path: Optional[str] = None,
    output_path: Optional[str] = None,
) -> str:
    image = Image.open(image_path).convert("RGBA")
    if mask_path and Path(mask_path).exists():
        mask = hf_client.load_mask(mask_path, image.size)
        cropped, _ = hf_client.crop_by_mask(image.convert("RGB"), mask)
        image = cropped.convert("RGBA")

    dest = Path(output_path or Path(image_path).with_name("i23d_source.png"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    image.convert("RGB").save(dest)
    return str(dest)


def generate_mesh_paths(
    *,
    image_path: str,
    output_dir: Path,
    token: Optional[str] = None,
    space_id: str = "",
    endpoint_url: str = "",
    mask_path: Optional[str] = None,
    remove_background: bool = True,
    progress_callback: Optional[Callable[[float, str], None]] = None,
) -> dict[str, str]:
    cb = progress_callback or (lambda *_: None)
    output_dir.mkdir(parents=True, exist_ok=True)

    cb(0.1, "Готовлю изображение для 3D...")
    prepared = prepare_source_image(
        image_path,
        mask_path=mask_path,
        output_path=str(output_dir / "source.png"),
    )

    if endpoint_url:
        cb(0.3, "Вызываю HF Inference Endpoint для 3D...")
        return hf_client.call_image_to_3d_endpoint(
            prepared,
            endpoint_url=endpoint_url,
            token=token,
            output_dir=output_dir,
        )

    if not space_id:
        raise RuntimeError("Задайте MODEL_I23D_SPACE или MODEL_I23D_ENDPOINT")

    cb(0.3, f"Считаю mesh на HF Space ({space_id})...")
    paths = hf_client.call_image_to_3d_space(
        prepared,
        space_id=space_id,
        token=token,
        output_dir=output_dir,
        remove_background=remove_background,
    )
    cb(0.9, "3D-файлы готовы")
    return paths
