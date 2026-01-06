from flask import Blueprint, jsonify, redirect, render_template, url_for
from sqlalchemy import text

from app.config import DATA_DIR
from app.extensions import db
from app.services.workspace import get_workspace

bp = Blueprint("main", __name__)


@bp.route("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        probe = DATA_DIR / ".health"
        probe.write_text("ok", encoding="utf-8")
    except Exception:
        return jsonify({"status": "error"}), 503
    return jsonify({"status": "ok"})


@bp.route("/")
def index():
    return redirect(url_for("main.studio"))


@bp.route("/studio")
def studio():
    project = get_workspace()
    return render_template("studio.html", project=project)


@bp.route("/studio/<int:project_id>")
def studio_legacy(project_id):
    return redirect(url_for("main.studio"))
