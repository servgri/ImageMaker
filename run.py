import os

from flask import Flask

from app import create_app
from app.services.server_lock import acquire_server_lock, release_server_lock

app: Flask = create_app()


def _debug_enabled() -> bool:
    flask_debug = os.getenv("FLASK_DEBUG")
    if flask_debug is not None:
        return flask_debug.strip().lower() in {"1", "true", "yes", "on"}
    return os.getenv("FLASK_ENV", "").strip().lower() == "development"


if __name__ == "__main__":
    acquire_server_lock()
    try:
        host = os.getenv("APP_HOST", "127.0.0.1")
        port = int(os.getenv("APP_PORT", "5055"))
        app.run(host=host, port=port, debug=_debug_enabled(), use_reloader=False)
    finally:
        release_server_lock()
