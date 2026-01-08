import json
import time
from typing import Any, Iterator

from flask import Blueprint, Response, current_app, jsonify

from app.models import Job

bp = Blueprint("api_jobs", __name__)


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


@bp.route("/jobs/<int:job_id>", methods=["GET"])
def get_job(job_id: int) -> Any:
    job = Job.query.get_or_404(job_id)
    return jsonify({
        "id": job.id,
        "generation_id": job.generation_id,
        "status": job.status,
        "progress": job.progress,
        "message": job.message,
        "error": _client_error(job.error),
    })


@bp.route("/jobs/<int:job_id>/stream", methods=["GET"])
def stream_job(job_id: int) -> Response:
    Job.query.get_or_404(job_id)
    app = current_app._get_current_object()

    def generate() -> Iterator[str]:
        last_key = None
        idle_ticks = 0
        while True:
            with app.app_context():
                job = Job.query.get(job_id)
                if not job:
                    yield 'data: {"status": "failed", "error": "Задача не найдена"}\n\n'
                    break
                progress = job.progress
                message = job.message
                status = job.status
                error = job.error

            key = (progress, message, status, error)
            if key != last_key or status in ("completed", "failed"):
                last_key = key
                idle_ticks = 0
                payload = {
                    "progress": progress,
                    "message": message,
                    "status": status,
                    "error": _client_error(error),
                }
                yield f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"
            else:
                idle_ticks += 1
                if idle_ticks % 30 == 0:
                    yield ": keepalive\n\n"

            if status in ("completed", "failed"):
                break
            time.sleep(0.5)

    return Response(
        generate(),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
