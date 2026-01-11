import shutil
import uuid
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, send_file
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import Asset, Generation, Project

bp = Blueprint("api_assets", __name__)

ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}


def _allowed(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_IMAGE_EXTENSIONS


def _safe_roots():
    return [
        Path(current_app.config["UPLOAD_FOLDER"]).resolve(),
        Path(current_app.config["OUTPUT_FOLDER"]).resolve(),
    ]


def _safe_unlink(path_value):
    if not path_value:
        return
    try:
        path = Path(path_value).resolve()
        roots = _safe_roots()
        if any(path == root or root in path.parents for root in roots) and path.exists() and path.is_file():
            path.unlink()
    except OSError:
        current_app.logger.warning("Could not delete file: %s", path_value)


def _collect_generation_paths(generation: Generation) -> set[str]:
    paths = set()
    if generation.output_path:
        paths.add(generation.output_path)
    if generation.preview_path:
        paths.add(generation.preview_path)
    paths.update(((generation.params or {}).get("mesh_paths") or {}).values())
    return {p for p in paths if p}


def _delete_assets_for_paths(project_id: int, paths: set[str]) -> None:
    if not paths:
        return
    assets = Asset.query.filter(
        Asset.project_id == project_id,
        Asset.file_path.in_(paths),
    ).all()
    for asset in assets:
        db.session.delete(asset)


def _remove_generation_output_dir(generation: Generation) -> None:
    output_dir = Path(current_app.config["OUTPUT_FOLDER"]) / str(generation.project_id) / f"gen_{generation.id}"
    if not output_dir.exists() or not output_dir.is_dir():
        return
    try:
        resolved = output_dir.resolve()
        output_root = Path(current_app.config["OUTPUT_FOLDER"]).resolve()
        if output_root in resolved.parents or resolved == output_root:
            shutil.rmtree(resolved)
    except OSError:
        current_app.logger.warning("Could not remove generation directory: %s", output_dir)


def _delete_generation_files(generation: Generation):
    paths = _collect_generation_paths(generation)
    for path in paths:
        _safe_unlink(path)
    _remove_generation_output_dir(generation)


def _prune_missing_assets(assets: list[Asset]) -> list[Asset]:
    valid = []
    removed = False
    for asset in assets:
        if asset.file_path and Path(asset.file_path).exists():
            valid.append(asset)
        else:
            db.session.delete(asset)
            removed = True
    if removed:
        db.session.commit()
    return valid


@bp.route("/assets/upload", methods=["POST"])
def upload_asset():
    from app.services.workspace import get_workspace

    project_id = request.form.get("project_id", type=int) or get_workspace().id
    Project.query.get_or_404(project_id)

    if "file" not in request.files:
        return jsonify({"error": "Нет файла"}), 400

    file = request.files["file"]
    if not file.filename or not _allowed(file.filename):
        return jsonify({"error": "Недопустимый файл"}), 400

    ext = file.filename.rsplit(".", 1)[1].lower()
    filename = f"{uuid.uuid4().hex[:12]}.{ext}"
    upload_dir = Path(current_app.config["UPLOAD_FOLDER"]) / str(project_id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = upload_dir / filename
    file.save(file_path)
    try:
        from PIL import Image

        with Image.open(file_path) as image:
            image.verify()
        with Image.open(file_path) as image:
            image.load()
            if max(image.size) > 8192:
                raise ValueError("too large")
    except Exception:
        file_path.unlink(missing_ok=True)
        return jsonify({"error": "Нужно изображение PNG, JPEG или WebP"}), 400

    asset_type = "image"
    asset = Asset(
        project_id=project_id,
        name=secure_filename(file.filename),
        file_path=str(file_path),
        asset_type=asset_type,
        is_ingredient=request.form.get("is_ingredient") == "true",
    )
    db.session.add(asset)
    db.session.commit()

    return jsonify({
        "id": asset.id,
        "name": asset.name,
        "file_path": asset.file_path,
        "asset_type": asset.asset_type,
    })


@bp.route("/assets/mask", methods=["POST"])
def upload_mask():
    from app.services.workspace import get_workspace

    project_id = request.form.get("project_id", type=int) or get_workspace().id
    Project.query.get_or_404(project_id)

    if "file" not in request.files:
        return jsonify({"error": "Нет файла"}), 400

    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "Недопустимый файл"}), 400

    filename = f"{uuid.uuid4().hex[:12]}.png"
    upload_dir = Path(current_app.config["UPLOAD_FOLDER"]) / str(project_id) / "masks"
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = upload_dir / filename
    file.save(file_path)
    try:
        from PIL import Image

        with Image.open(file_path) as image:
            image.load()
            image.convert("L").save(file_path, format="PNG")
    except Exception:
        file_path.unlink(missing_ok=True)
        return jsonify({"error": "Маска должна быть изображением"}), 400

    return jsonify({"file_path": str(file_path), "name": filename})


@bp.route("/assets/<int:project_id>", methods=["GET"])
def list_assets(project_id):
    Project.query.get_or_404(project_id)
    assets = Asset.query.filter_by(project_id=project_id).order_by(Asset.created_at.desc()).all()
    assets = _prune_missing_assets(assets)
    return jsonify([
        {
            "id": a.id,
            "name": a.name,
            "file_path": a.file_path,
            "asset_type": a.asset_type,
            "is_ingredient": a.is_ingredient,
        }
        for a in assets
    ])


@bp.route("/assets/<int:asset_id>/ingredient", methods=["POST"])
def toggle_ingredient(asset_id):
    asset = Asset.query.get_or_404(asset_id)
    data = request.get_json(silent=True) or {}
    asset.is_ingredient = data.get("is_ingredient", not asset.is_ingredient)
    db.session.commit()
    return jsonify({"id": asset.id, "is_ingredient": asset.is_ingredient})


@bp.route("/assets/<int:asset_id>/download", methods=["GET"])
def download_asset(asset_id):
    asset = Asset.query.get_or_404(asset_id)
    path = Path(asset.file_path) if asset.file_path else None
    if not path or not path.exists():
        db.session.delete(asset)
        db.session.commit()
        return jsonify({"error": "Файл не найден"}), 404
    return send_file(asset.file_path, as_attachment=True, download_name=asset.name)


@bp.route("/generations/<int:generation_id>/download", methods=["GET"])
def download_generation(generation_id):
    generation = Generation.query.get_or_404(generation_id)
    fmt = request.args.get("format", "default")

    if generation.mode == "photo-to-3d" and fmt != "default":
        paths = (generation.params or {}).get("mesh_paths", {})
        path = paths.get(fmt)
        if path:
            return send_file(path, as_attachment=True)
        return jsonify({"error": f"Формат {fmt} недоступен"}), 404

    if not generation.output_path:
        return jsonify({"error": "Нет результата"}), 404
    if not Path(generation.output_path).exists():
        return jsonify({"error": "Файл не найден"}), 404
    return send_file(generation.output_path, as_attachment=True)


@bp.route("/generations/<int:generation_id>", methods=["DELETE"])
def delete_generation(generation_id):
    generation = Generation.query.get_or_404(generation_id)
    paths = _collect_generation_paths(generation)
    _delete_assets_for_paths(generation.project_id, paths)
    _delete_generation_files(generation)
    db.session.delete(generation)
    db.session.commit()
    return jsonify({"deleted": True, "id": generation_id})


@bp.route("/generations/<int:generation_id>/favorite", methods=["POST"])
def toggle_favorite(generation_id):
    generation = Generation.query.get_or_404(generation_id)
    data = request.get_json(silent=True) or {}
    generation.is_favorite = data.get("is_favorite", not generation.is_favorite)
    db.session.commit()
    return jsonify({"id": generation.id, "is_favorite": generation.is_favorite})


@bp.route("/generations/<int:generation_id>/ingredient", methods=["POST"])
def add_generation_as_ingredient(generation_id):
    generation = Generation.query.get_or_404(generation_id)
    if generation.mode == "photo-to-3d":
        return jsonify({"error": "3D-модель нельзя добавить в источники"}), 400
    if not generation.output_path or not Path(generation.output_path).exists():
        return jsonify({"error": "Нет результата"}), 400

    existing = Asset.query.filter_by(
        project_id=generation.project_id,
        file_path=generation.output_path,
        is_ingredient=True,
    ).first()
    if existing:
        return jsonify({"id": existing.id, "is_ingredient": True})

    asset = Asset(
        project_id=generation.project_id,
        name=f"gen_{generation.id}",
        file_path=generation.output_path,
        asset_type="image",
        is_ingredient=True,
    )
    db.session.add(asset)
    db.session.commit()
    return jsonify({"id": asset.id, "is_ingredient": True})


@bp.route("/generations/<int:generation_id>/preview.glb", methods=["GET"])
def preview_glb(generation_id):
    generation = Generation.query.get_or_404(generation_id)
    path = generation.preview_path
    if not path or not Path(path).exists():
        paths = (generation.params or {}).get("mesh_paths", {})
        path = paths.get("glb")
    if not path:
        return jsonify({"error": "Нет превью"}), 404
    return send_file(path, mimetype="model/gltf-binary")
