# ImageStudio — remote-API Flask app (no local ML, no apt).
# Builder: pip into a venv. Runtime: copy venv + app sources only.

FROM python:3.12-slim-bookworm AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

COPY requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --disable-pip-version-check -r requirements.txt \
    && find /opt/venv -type d -name "__pycache__" -exec rm -rf {} + \
    && find /opt/venv -type f -name "*.pyc" -delete

FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    APP_HOST=0.0.0.0 \
    APP_PORT=5055 \
    FLASK_DEBUG=0 \
    GUNICORN_TIMEOUT=600

WORKDIR /app

RUN groupadd --gid 1000 app \
    && useradd --uid 1000 --gid app --home-dir /app --shell /usr/sbin/nologin --no-create-home app \
    && mkdir -p /app/data \
    && chown app:app /app /app/data

COPY --from=builder --chown=app:app /opt/venv /opt/venv
COPY --chown=app:app run.py .
COPY --chown=app:app app/ ./app/

USER app

EXPOSE 5055

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os,urllib.request; p=os.environ.get('APP_PORT','5055'); urllib.request.urlopen(f'http://127.0.0.1:{p}/health', timeout=4)"

CMD ["sh", "-c", "gunicorn --bind 0.0.0.0:${APP_PORT:-5055} --workers 1 --threads 4 --timeout ${GUNICORN_TIMEOUT:-600} run:app"]
