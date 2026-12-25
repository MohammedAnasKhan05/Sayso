# Lightweight production image for Sayso FastAPI backend (Render Free, 512 MB RAM)
# Uses remote Hugging Face ZeroGPU Space for Whisper & Qwen3-TTS (no local ML weights).

FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000 \
    INFERENCE_MODE=remote \
    WHISPER_PRELOAD_ON_STARTUP=false \
    TTS_PRELOAD_ON_STARTUP=false

WORKDIR /app

# Install slim production dependencies only
COPY requirements-render.txt ./
RUN pip install --no-cache-dir -r requirements-render.txt

# Copy only application code and Alembic migration metadata
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./alembic.ini

# Run as non-root user
RUN adduser --disabled-password --gecos "" appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Bind to Render's injected $PORT (defaults to 8000 locally). Single worker stays lean in 512 MB RAM.
# Do NOT run destructive migrations automatically on startup; run `alembic upgrade head` explicitly.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
