# PYTHON_IMAGE can point at a mirror or an internal registry; the default is the official image.
ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE} AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
# tesseract-ocr: local OCR for scanned PDF statements (data never leaves the server)
RUN apt-get update && apt-get install -y --no-install-recommends libpq5 curl tesseract-ocr tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY financial-analyst ./financial-analyst
COPY docker-entrypoint.sh /docker-entrypoint.sh
RUN chmod +x /docker-entrypoint.sh && useradd --system --uid 10001 --home /app appuser \
    && mkdir -p /data/storage && chown -R appuser /data
USER appuser
ENV STORAGE_PATH=/data/storage
# Proxies whose X-Forwarded-For uvicorn trusts. "*" suits Compose, where only the web container can
# reach the API; set it to your proxy's address when the API is reachable in any other way.
ENV FORWARDED_ALLOW_IPS="*"
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://localhost:8000/health/live || exit 1
ENTRYPOINT ["/docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
