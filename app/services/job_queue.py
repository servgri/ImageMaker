import logging
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

from app.extensions import db
from app.models import Generation, Job

logger = logging.getLogger(__name__)


class JobQueue:
    def __init__(self):
        self._executor: Optional[ThreadPoolExecutor] = None
        self._app = None
        self._listeners: dict[int, list] = {}
        self._lock = threading.Lock()

    def init_app(self, app):
        self._app = app
        workers = app.config.get("MAX_WORKERS", 1)
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="gen")

    def subscribe(self, job_id: int, callback: Callable):
        with self._lock:
            self._listeners.setdefault(job_id, []).append(callback)

    def _notify(self, job_id: int, progress: float, message: str, status: str = "running"):
        with self._lock:
            listeners = list(self._listeners.get(job_id, []))
        for cb in listeners:
            try:
                cb(progress, message, status)
            except Exception as exc:
                logger.debug("Listener error: %s", exc)

    def _update_job(self, job_id: int, progress: float, message: str, status: str = "running"):
        with self._app.app_context():
            job = Job.query.get(job_id)
            if job:
                job.progress = progress
                job.message = message
                job.status = status
                db.session.commit()
        self._notify(job_id, progress, message, status)

    def enqueue(self, job_id: int, task_fn: Callable):
        if not self._executor:
            raise RuntimeError("Job queue not initialized")
        with self._app.app_context():
            job = Job.query.get(job_id)
            if job:
                job.status = "running"
                job.message = "Запуск..."
                db.session.commit()
                if job.generation:
                    job.generation.status = "running"
                    db.session.commit()
        self._executor.submit(self._run_task, job_id, task_fn)

    def _run_task(self, job_id: int, task_fn: Callable):
        with self._app.app_context():
            job = Job.query.get(job_id)
            if not job:
                return
            if job.status != "running":
                job.status = "running"
                db.session.commit()

            def progress_callback(progress: float, message: str):
                self._update_job(job_id, progress, message, "running")

            try:
                task_fn(progress_callback)
                job = Job.query.get(job_id)
                if not job:
                    return
                job.status = "completed"
                job.progress = 1.0
                job.message = "Готово"
                job.finished_at = datetime.now(timezone.utc)
                if job.generation:
                    job.generation.status = "completed"
                db.session.commit()
                self._notify(job_id, 1.0, "Готово", "completed")
            except Exception as exc:
                logger.exception("Job %s failed", job_id)
                job = Job.query.get(job_id)
                if not job:
                    return
                err_text = str(exc).strip() or type(exc).__name__
                job.status = "failed"
                job.error = err_text
                job.message = "Ошибка"
                job.finished_at = datetime.now(timezone.utc)
                if job.generation:
                    job.generation.status = "failed"
                db.session.commit()
                self._notify(job_id, job.progress or 0, err_text, "failed")


job_queue = JobQueue()


def init_job_queue(app):
    job_queue.init_app(app)


def recover_stuck_jobs(app):
    """Mark orphaned running jobs as failed after server restart."""
    with app.app_context():
        stuck = Job.query.filter_by(status="running").all()
        for job in stuck:
            job.status = "failed"
            job.error = "Сервер перезапустился во время задачи. Запустите ещё раз."
            job.message = "Ошибка"
            job.finished_at = datetime.now(timezone.utc)
            if job.generation:
                job.generation.status = "failed"
        if stuck:
            db.session.commit()
            logger.info("Recovered %s stuck job(s)", len(stuck))


def fail_orphaned_queued_jobs(app):
    """Fail queued jobs left from a previous server session (not picked up by executor)."""
    from datetime import datetime, timezone

    boot_marker = Path(__file__).resolve().parent.parent.parent / "data" / ".boot_time"
    boot_time = datetime.now(timezone.utc)
    boot_marker.parent.mkdir(parents=True, exist_ok=True)
    boot_marker.write_text(boot_time.isoformat(), encoding="utf-8")

    with app.app_context():
        orphaned = Job.query.filter_by(status="queued").all()
        for job in orphaned:
            job.status = "failed"
            job.error = "Сервер перезапустился до запуска задачи. Нажмите кнопку ещё раз."
            job.message = "Ошибка"
            job.finished_at = datetime.now(timezone.utc)
            if job.generation:
                job.generation.status = "failed"
        if orphaned:
            db.session.commit()
            logger.info("Cleared %s orphaned queued job(s)", len(orphaned))


def make_output_path(project_id: int, ext: str) -> Path:
    output_dir = Path(current_app.config["OUTPUT_FOLDER"]) / str(project_id)
    output_dir.mkdir(parents=True, exist_ok=True)
    return output_dir / f"{uuid.uuid4().hex[:12]}.{ext}"
