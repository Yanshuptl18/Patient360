# ==============================================================================
# Patient360 Backend: Multi-Stage Production Dockerfile
# ==============================================================================

# ------------------------------------------------------------------------------
# Stage 1: Build Dependencies
# ------------------------------------------------------------------------------
FROM python:3.11-slim AS builder

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .

RUN pip install --no-cache-dir --user --upgrade pip && \
    pip install --no-cache-dir --user -r requirements.txt

# ------------------------------------------------------------------------------
# Stage 2: Minimal Runtime Environment
# ------------------------------------------------------------------------------
FROM python:3.11-slim AS runner

RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    && tesseract --version \
    && rm -rf /var/lib/apt/lists/*

# Security: Create unprivileged application user
RUN groupadd -g 10001 appgroup && \
    useradd -u 10001 -g appgroup -s /bin/false -m appuser

WORKDIR /app

# Copy installed Python packages from builder stage
COPY --from=builder /root/.local /home/appuser/.local

# Set runtime environment variables
ENV PATH="/home/appuser/.local/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ENVIRONMENT=production \
    HF_HUB_DISABLE_XET=1 \
    TESSERACT_CMD=/usr/bin/tesseract

# Copy application source code, Alembic migration metadata, and curated demo assets
COPY --chown=appuser:appgroup backend /app/backend
COPY --chown=appuser:appgroup alembic /app/alembic
COPY --chown=appuser:appgroup alembic.ini /app/alembic.ini
COPY --chown=appuser:appgroup pyproject.toml /app/pyproject.toml
COPY --chown=appuser:appgroup demo_data /app/demo_data
COPY --chown=appuser:appgroup evaluation_data /app/evaluation_data
COPY --chown=appuser:appgroup evaluation_reports /app/evaluation_reports

# Prepare writable storage directory for uploaded documents
RUN mkdir -p /app/storage/documents /tmp/patient360_documents && \
    chown -R appuser:appgroup /app/storage /tmp/patient360_documents

USER appuser

# Host-provided dynamic port support (defaults to 8080 in Docker)
ENV PORT=8080
EXPOSE 8080

# Container liveness healthcheck
HEALTHCHECK --interval=20s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request, os; p = os.environ.get('PORT', '8080'); urllib.request.urlopen(f'http://127.0.0.1:{p}/health/live')" || exit 1

# Run database migrations safely, then launch single-worker ASGI server
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1"]
