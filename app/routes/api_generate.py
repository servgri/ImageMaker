import logging
import shutil
from pathlib import Path
from typing import Any, Optional

from flask import Blueprint, current_app, jsonify, request, url_for

from app.extensions import db
from app.models import Project
from app.services.generation_runner import create_generation_job, run_generation
from app.services.job_queue import job_queue
from app.services.paths import resolve_media_path
from app.services.workspace import get_workspace

logger = logging.getLogger(__name__)


def _client_error(message: str | None) -> str | None:
    if not message:
        return None
    text = message.strip()
    lowered = text.lower()
    if "zerogpu" in lowered or "quota" in lowered:
        return "Сервис 3D сейчас перегружен. Повторите через несколько минут."
    if "hugging face pro" in lowered:
        return "Сервис 3D сейчас перегружен. Повторите через несколько минут."
    if "unauthorized" in lowered or "401" in text or "invalid token" in lowered:
        return "Проверьте API-ключ OpenRouter или Hugging Face."
    if "space " in lowered and ("triposr" in lowered or "не имеет" in lowered):
        return "Не удалось собрать 3D-модель. Повторите попытку."
    if "\\users\\" in lowered or "/data/" in lowered or "traceback" in lowered:
        return "Не удалось обработать файл."
    if len(text) > 220:
        return text[:220] + "…"
    return text

bp = Blueprint("api_generate", __name__)


def _enqueue(generation: Any, job: Any) -> Any:
    generation_id = int(generation.id)
    job_id = int(job.id)

    def _task(callback: Any, gid: int = generation_id) -> None:
        return run_generation(gid, callback)

    job_queue.enqueue(job_id, _task)
    return jsonify({"generation_id": generation_id, "job_id": job_id})


def _safe_remove_project_dirs(project_id: int) -> None:
    roots = (
        Path(current_app.config["UPLOAD_FOLDER"]) / str(project_id),
        Path(current_app.config["OUTPUT_FOLDER"]) / str(project_id),
    )
    for path in roots:
        try:
            if path.exists() and path.is_dir():
                shutil.rmtree(path)
        except OSError:
            logger.warning("Could not remove project directory: %s", path)


def _serialize_generation(generation: Any) -> dict[str, Any]:
    return {
        "id": generation.id,
        "mode": generation.mode,
        "prompt": generation.prompt,
        "negative_prompt": generation.negative_prompt,
        "status": generation.status,
        "output_path": generation.output_path,
        "preview_path": generation.preview_path,
        "is_favorite": generation.is_favorite,
        "params": generation.params,
        "job": {
            "id": generation.job.id,
            "status": generation.job.status,
            "progress": generation.job.progress,
            "message": generation.job.message,
            "error": _client_error(generation.job.error),
        } if generation.job else None,
        "created_at": generation.created_at.isoformat() if generation.created_at else None,
    }


def _resolve_project_id(data: dict[str, Any]) -> int:
    project_id = data.get("project_id")
    if project_id:
        try:
            return int(project_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("project_id должен быть числом") from exc
    return get_workspace().id


def _clamp_int(value: Any, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value if value is not None else default)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(maximum, parsed))


def _clamp_float(value: Any, default: float, minimum: float, maximum: float) -> float:
    try:
        parsed = float(value if value is not None else default)
    except (TypeError, ValueError):
        parsed = default
    return max(minimum, min(maximum, parsed))


def _optional_path(value: Optional[str]) -> Optional[str]:
    if not value:
        return None
    return str(
        resolve_media_path(
            value,
            current_app.config["UPLOAD_FOLDER"],
            current_app.config["OUTPUT_FOLDER"],
        )
    )


def _try_optional_path(value: Optional[str]) -> tuple[Optional[str], Optional[Any]]:
    if not value:
        return None, None
    try:
        return _optional_path(value), None
    except (ValueError, FileNotFoundError) as exc:
        return None, (jsonify({"error": str(exc)}), 400)


def _required_path(value: Optional[str], field: str = "source_path") -> tuple[Optional[str], Optional[Any]]:
    if not value:
        return None, (jsonify({"error": f"{field} обязателен"}), 400)
    return _try_optional_path(value)


def _start_job(project_id: int, mode: str, prompt: str, params: dict[str, Any]) -> Any:
    try:
        generation, job = create_generation_job(project_id, mode, prompt, params)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    return _enqueue(generation, job)


@bp.route("/projects", methods=["POST"])
def create_project() -> Any:
    data = request.get_json(silent=True) or {}
    name = data.get("name", "Untitled Project")
    project = Project(name=name)
    db.session.add(project)
    db.session.commit()
    return jsonify({"id": project.id, "name": project.name})


@bp.route("/projects/<int:project_id>", methods=["DELETE"])
def delete_project(project_id: int) -> Any:
    project = Project.query.get_or_404(project_id)
    next_project = Project.query.filter(Project.id != project.id).order_by(Project.updated_at.desc()).first()
    db.session.delete(project)
    db.session.commit()
    _safe_remove_project_dirs(project_id)
    return jsonify({
        "deleted": True,
        "next_project_id": next_project.id if next_project else None,
        "redirect_url": url_for("main.studio", project_id=next_project.id) if next_project else url_for("main.index"),
    })


@bp.route("/generations", methods=["GET"])
def list_generations() -> Any:
    from app.models import Generation

    project = get_workspace()
    gens = Generation.query.filter_by(project_id=project.id).order_by(Generation.created_at.desc()).all()
    return jsonify([_serialize_generation(item) for item in gens])


@bp.route("/projects/<int:project_id>/generations", methods=["GET"])
def list_generations_legacy(project_id: int) -> Any:
    from app.models import Generation

    Project.query.get_or_404(project_id)
    gens = Generation.query.filter_by(project_id=project_id).order_by(Generation.created_at.desc()).all()
    return jsonify([_serialize_generation(item) for item in gens])


@bp.route("/generate/image", methods=["POST"])
def generate_image() -> Any:
    data = request.get_json(silent=True) or {}
    try:
        project_id = _resolve_project_id(data)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    prompt = (data.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"error": "prompt обязателен"}), 400
    if len(prompt) > 4000:
        return jsonify({"error": "prompt слишком длинный"}), 400
    width = _clamp_int(data.get("width") or data.get("size"), 1024, 256, 2048)
    params = {
        "width": width,
        "height": _clamp_int(data.get("height"), width, 256, 2048),
        "seed": data.get("seed"),
        "negative_prompt": (data.get("negative_prompt") or "")[:2000],
    }
    return _start_job(project_id, "text-to-image", prompt, params)


@bp.route("/generate/edit", methods=["POST"])
def generate_edit() -> Any:
    data = request.get_json(silent=True) or {}
    try:
        project_id = _resolve_project_id(data)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    source, error = _required_path(data.get("source_path"))
    if error:
        return error
    prompt = (data.get("prompt") or "").strip()
    if not prompt:
        return jsonify({"error": "prompt обязателен"}), 400
    mask_path, mask_error = _try_optional_path(data.get("mask_path"))
    if mask_error:
        return mask_error
    params = {
        "source_path": source,
        "mask_path": mask_path,
        "steps": _clamp_int(data.get("steps"), 28, 1, 100),
        "guidance_scale": _clamp_float(data.get("guidance_scale"), 7.5, 1.0, 20.0),
        "seed": data.get("seed"),
        "negative_prompt": (data.get("negative_prompt") or "")[:2000],
    }
    return _start_job(project_id, "edit-image", prompt, params)


@bp.route("/generate/remove-bg", methods=["POST"])
def generate_remove_bg() -> Any:
    data = request.get_json(silent=True) or {}
    try:
        project_id = _resolve_project_id(data)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    source, error = _required_path(data.get("source_path"))
    if error:
        return error
    params = {"source_path": source}
    return _start_job(project_id, "remove-bg", "Удалить фон", params)


@bp.route("/generate/3d", methods=["POST"])
def generate_3d() -> Any:
    data = request.get_json(silent=True) or {}
    try:
        project_id = _resolve_project_id(data)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    source, error = _required_path(data.get("source_path"))
    if error:
        return error
    mask_path, mask_error = _try_optional_path(data.get("mask_path"))
    if mask_error:
        return mask_error
    params = {
        "source_path": source,
        "mask_path": mask_path,
        "remove_background": data.get("remove_background", True),
    }
    return _start_job(project_id, "photo-to-3d", data.get("prompt") or "3D-модель", params)


@bp.route("/generate/upscale", methods=["POST"])
def generate_upscale() -> Any:
    data = request.get_json(silent=True) or {}
    try:
        project_id = _resolve_project_id(data)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    source, error = _required_path(data.get("source_path"))
    if error:
        return error
    scale = _clamp_int(data.get("scale"), 4, 2, 4)
    if scale not in {2, 4}:
        scale = 4
    params = {
        "source_path": source,
        "scale": scale,
        "max_side": _clamp_int(data.get("max_side"), 2048, 512, 4096),
    }
    return _start_job(project_id, "upscale-image", "Увеличить", params)


@bp.route("/generate/inpaint", methods=["POST"])
def generate_inpaint() -> Any:
    data = request.get_json(silent=True) or {}
    try:
        project_id = _resolve_project_id(data)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    source, error = _required_path(data.get("source_path"))
    if error:
        return error

    task = data.get("task", "object")
    mask_value = data.get("mask_path")
    if task != "watermark" and not mask_value:
        return jsonify({"error": "source_path и mask_path обязательны"}), 400
    mask_path, mask_error = _try_optional_path(mask_value)
    if mask_error:
        return mask_error

    mode = "watermark-image" if task == "watermark" else "inpaint-image"
    label = "Убрать водяной знак" if task == "watermark" else "Удалить объект"
    params = {
        "source_path": source,
        "mask_path": mask_path,
        "task": task,
        "steps": _clamp_int(data.get("steps"), 28, 1, 100),
        "guidance_scale": _clamp_float(data.get("guidance_scale"), 7.5, 1.0, 20.0),
        "negative_prompt": (data.get("negative_prompt") or "")[:2000],
        "seed": data.get("seed"),
    }
    return _start_job(project_id, mode, data.get("prompt") or label, params)
