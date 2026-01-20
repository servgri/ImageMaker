from pathlib import Path
from typing import Any, Callable, Optional

from flask import current_app

from app.extensions import db
from app.models import Generation, Job, Project
from app.services.inference import image_ops
from app.services.job_queue import make_output_path
from app.services.model_manager import model_manager
from app.services.paths import resolve_media_path


def create_generation_job(project_id: int, mode: str, prompt: str, params: dict) -> tuple[Generation, Job]:
    if Project.query.get(project_id) is None:
        raise ValueError("Проект не найден")
    generation = Generation(
        project_id=project_id,
        mode=mode,
        prompt=prompt,
        negative_prompt=params.get("negative_prompt", ""),
        params=params,
        status="queued",
    )
    db.session.add(generation)
    db.session.flush()

    task_map = {
        "text-to-image": "t2i",
        "edit-image": "edit",
        "remove-bg": "remove-bg",
        "photo-to-3d": "i23d",
        "upscale-image": "upscale",
        "inpaint-image": "inpaint",
        "watermark-image": "inpaint",
    }
    job = Job(generation_id=generation.id, task_type=task_map.get(mode, mode), status="queued")
    db.session.add(job)
    db.session.commit()
    return generation, job


def run_generation(generation_id: int, progress_callback: Callable[[float, str], None]) -> None:
    generation = Generation.query.get(generation_id)
    if not generation:
        raise RuntimeError(f"Generation {generation_id} not found")

    backend = model_manager.backend()
    label = "OpenRouter" if backend == "openrouter" else "Hugging Face"
    progress_callback(0.02, f"Старт через {label}...")
    params = generation.params or {}
    mode = generation.mode

    runners = {
        "text-to-image": _run_text_to_image,
        "edit-image": _run_edit,
        "remove-bg": _run_remove_bg,
        "photo-to-3d": _run_3d,
        "upscale-image": _run_upscale,
        "inpaint-image": _run_inpaint_image,
        "watermark-image": _run_inpaint_image,
    }
    runner = runners.get(mode)
    if not runner:
        raise ValueError(f"Неизвестный режим: {mode}")
    runner(generation, params, progress_callback)


def _media(path_value: Optional[str]) -> str:
    if not path_value:
        raise ValueError("source_path обязателен")
    resolved = resolve_media_path(
        path_value,
        current_app.config["UPLOAD_FOLDER"],
        current_app.config["OUTPUT_FOLDER"],
    )
    return str(resolved)


def _optional_media(path_value: Optional[str]) -> Optional[str]:
    if not path_value:
        return None
    return _media(path_value)


def _save_png(generation: Generation, image: Any, *, alpha: bool = False) -> None:
    output_path = make_output_path(generation.project_id, "png")
    from app.services.inference.hf_client import save_image

    if alpha and getattr(image, "mode", "") != "RGBA":
        image = image.convert("RGBA")
    save_image(image, output_path)
    generation.output_path = str(output_path)
    generation.preview_path = str(output_path)
    db.session.commit()


def _run_text_to_image(generation: Generation, params: dict, progress_callback: Callable[[float, str], None]) -> None:
    size = int(params.get("width") or params.get("size") or 1024)
    image = image_ops.generate_image(
        prompt=generation.prompt,
        backend=model_manager.backend(),
        openrouter=model_manager.openrouter(),
        hf=model_manager.huggingface(),
        openrouter_model=current_app.config.get("OPENROUTER_T2I_MODEL") or "",
        hf_model=current_app.config.get("MODEL_T2I") or "",
        width=size,
        height=int(params.get("height") or size),
        seed=_as_int(params.get("seed")),
        negative_prompt=generation.negative_prompt or "",
        progress_callback=progress_callback,
    )
    _save_png(generation, image)


def _run_edit(generation: Generation, params: dict, progress_callback: Callable[[float, str], None]) -> None:
    source = _media(params.get("source_path"))
    image = image_ops.edit_image(
        image_path=source,
        prompt=generation.prompt,
        backend=model_manager.backend(),
        openrouter=model_manager.openrouter(),
        hf=model_manager.huggingface(),
        openrouter_model=current_app.config.get("OPENROUTER_EDIT_MODEL") or "",
        hf_model=current_app.config.get("MODEL_EDIT") or "",
        space_id=current_app.config.get("MODEL_EDIT_SPACE") or "",
        token=current_app.config.get("HF_TOKEN"),
        mask_path=_optional_media(params.get("mask_path")),
        negative_prompt=generation.negative_prompt or "",
        steps=int(params.get("steps") or 28),
        guidance_scale=float(params.get("guidance_scale") or 7.5),
        seed=_as_int(params.get("seed")),
        progress_callback=progress_callback,
    )
    _save_png(generation, image)


def _run_remove_bg(generation: Generation, params: dict, progress_callback: Callable[[float, str], None]) -> None:
    source = _media(params.get("source_path"))
    image = image_ops.remove_background(
        image_path=source,
        token=current_app.config.get("HF_TOKEN"),
        model=current_app.config.get("MODEL_BG") or "",
        space_id=current_app.config.get("MODEL_BG_SPACE") or "",
        backend=model_manager.backend(),
        openrouter=model_manager.openrouter(),
        openrouter_model=current_app.config.get("OPENROUTER_EDIT_MODEL") or "",
        progress_callback=progress_callback,
    )
    _save_png(generation, image, alpha=True)


def _run_3d(generation: Generation, params: dict, progress_callback: Callable[[float, str], None]) -> None:
    from app.services.inference import image_to_3d
    from app.services.mesh_utils import convert_glb_to_obj, convert_to_fbx

    source = _media(params.get("source_path"))
    output_dir = Path(current_app.config["OUTPUT_FOLDER"]) / str(generation.project_id) / f"gen_{generation.id}"
    paths = image_to_3d.generate_mesh_paths(
        image_path=source,
        output_dir=output_dir,
        token=current_app.config.get("HF_TOKEN"),
        space_id=current_app.config.get("MODEL_I23D_SPACE") or "",
        endpoint_url=current_app.config.get("MODEL_I23D_ENDPOINT") or "",
        mask_path=_optional_media(params.get("mask_path")),
        remove_background=_as_bool(params.get("remove_background"), True),
        progress_callback=progress_callback,
    )
    glb = paths.get("glb")
    if glb:
        if "obj" not in paths:
            obj = convert_glb_to_obj(glb, str(output_dir / "mesh.obj"))
            if obj:
                paths["obj"] = obj
        blender_path = current_app.config.get("BLENDER_PATH") or None
        fbx = convert_to_fbx(glb, str(output_dir / "mesh.fbx"), blender_path)
        if fbx:
            paths["fbx"] = fbx
    generation.output_path = paths.get("glb") or paths.get("gltf") or paths.get("obj") or paths.get("fbx")
    generation.preview_path = paths.get("glb") or paths.get("gltf") or generation.output_path
    generation.params = {**(generation.params or {}), "mesh_paths": paths}
    db.session.commit()


def _run_upscale(generation: Generation, params: dict, progress_callback: Callable[[float, str], None]) -> None:
    source = _media(params.get("source_path"))
    image = image_ops.upscale_image(
        image_path=source,
        hf=model_manager.huggingface(),
        model=current_app.config.get("MODEL_UPSCALE") or "",
        scale=int(params.get("scale") or 4),
        max_side=int(params.get("max_side") or 2048),
        progress_callback=progress_callback,
    )
    _save_png(generation, image)


def _run_inpaint_image(generation: Generation, params: dict, progress_callback: Callable[[float, str], None]) -> None:
    source = _media(params.get("source_path"))
    image = image_ops.inpaint_image(
        image_path=source,
        mask_path=_optional_media(params.get("mask_path")),
        task=params.get("task") or ("watermark" if generation.mode == "watermark-image" else "object"),
        prompt=generation.prompt or "",
        backend=model_manager.backend(),
        openrouter=model_manager.openrouter(),
        hf=model_manager.huggingface(),
        openrouter_model=current_app.config.get("OPENROUTER_EDIT_MODEL") or "",
        hf_model=current_app.config.get("MODEL_INPAINT") or current_app.config.get("MODEL_EDIT") or "",
        space_id=current_app.config.get("MODEL_INPAINT_SPACE") or current_app.config.get("MODEL_EDIT_SPACE") or "",
        token=current_app.config.get("HF_TOKEN"),
        steps=int(params.get("steps") or 28),
        guidance_scale=float(params.get("guidance_scale") or 7.5),
        seed=_as_int(params.get("seed")),
        progress_callback=progress_callback,
    )
    _save_png(generation, image)


def _as_int(value: Any) -> Optional[int]:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _as_bool(value: Any, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default
