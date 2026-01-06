import logging
import os

from dotenv import load_dotenv
from flask import Flask

from app.config import DATA_DIR, OUTPUT_DIR, UPLOAD_DIR, Config
from app.extensions import db

logger = logging.getLogger(__name__)


def create_app(config_class: type = Config) -> Flask:
    load_dotenv()
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    app = Flask(__name__)
    app.config.from_object(config_class)

    for directory in (DATA_DIR, UPLOAD_DIR, OUTPUT_DIR):
        directory.mkdir(parents=True, exist_ok=True)

    hf_home = app.config.get("HF_HOME")
    if hf_home:
        os.environ.setdefault("HF_HOME", str(hf_home))

    db.init_app(app)

    from app.routes.api_assets import bp as assets_bp
    from app.routes.api_generate import bp as generate_bp
    from app.routes.api_jobs import bp as jobs_bp
    from app.routes.main import bp as main_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(generate_bp, url_prefix="/api")
    app.register_blueprint(jobs_bp, url_prefix="/api")
    app.register_blueprint(assets_bp, url_prefix="/api")

    with app.app_context():
        db.create_all()
        from app.services.job_queue import fail_orphaned_queued_jobs, init_job_queue, recover_stuck_jobs

        init_job_queue(app)
        recover_stuck_jobs(app)
        fail_orphaned_queued_jobs(app)

    @app.context_processor
    def inject_globals() -> dict[str, str]:
        return {"app_name": "ImageStudio"}

    logger.info("ImageStudio backend=%s port=%s", Config.resolved_backend(), app.config.get("APP_PORT"))
    return app
