# SocialPilot — Production Dockerfile
FROM python:3.10-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    # Which app module to run. Override via Render env vars:
    #   APP_MODULE=backend_main:app  → full AI pipeline  (needs ANTHROPIC_API_KEY)
    #   APP_MODULE=backend_main_simple:app → demo mode (default, no API key needed)
    APP_MODULE=backend_main_simple:app \
    PORT=8000

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN useradd --create-home --shell /bin/bash appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# FIXED: Use shell form + uvicorn so APP_MODULE env var is expanded at runtime
CMD uvicorn ${APP_MODULE} --host 0.0.0.0 --port ${PORT}

