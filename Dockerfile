FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_NO_CACHE=1

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml uv.lock README.md ./
COPY services ./services
COPY ml ./ml

RUN uv sync --frozen --no-dev

RUN useradd --create-home --shell /bin/bash dataforge && \
    chown -R dataforge:dataforge /app
USER dataforge

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\", \"8000\")}/health', timeout=3)"

CMD ["sh", "-c", ".venv/bin/uvicorn services.api.app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
