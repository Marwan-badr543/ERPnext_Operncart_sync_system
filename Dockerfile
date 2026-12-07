# ── ERPNext ↔ OpenCart sync API ──────────────────────────────────────────────
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# install dependencies first to benefit from layer caching
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# run as an unprivileged user; /app must stay writable because the app writes
# logger.log and the Telegram session file into the project root
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=4)" || exit 1

# main.py binds to localhost only, so uvicorn is started directly on 0.0.0.0
CMD ["uvicorn", "app.controller.endpoints:app", "--host", "0.0.0.0", "--port", "8000"]
