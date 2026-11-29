# Backend image: used by both the web (gunicorn) and the worker (manage.py mj_worker) service.
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    MEDIA_ROOT=/data/media \
    STATIC_ROOT=/data/static

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY . .
RUN useradd --system --uid 1000 --home /app igen \
    && mkdir -p /data/media /data/static \
    && chown -R igen /data
USER igen

EXPOSE 8000
CMD ["sh", "/app/docker-entrypoint.sh"]
