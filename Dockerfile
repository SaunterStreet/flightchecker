# ---------- Stage 1: deps ----------
FROM python:3.12-slim AS builder

ENV PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build
COPY requirements.txt .
RUN pip install --prefix=/install -r requirements.txt

# ---------- Stage 2: runtime ----------
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app

# curl for the container healthcheck, gosu to drop privileges after fixing
# ownership of the mounted /data volume (bind mounts arrive root-owned on Linux)
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl gosu \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /usr/sbin/nologin botuser

WORKDIR /app
COPY --from=builder /install /usr/local
COPY app ./app
COPY docker-entrypoint.sh /docker-entrypoint.sh

RUN mkdir -p /data \
    && chmod +x /docker-entrypoint.sh \
    && chown -R botuser:botuser /data /app

# Simple in-app healthcheck endpoint (health.py serves GET /health on 8080)
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=10s --start-period=30s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8080/health || exit 1

ENTRYPOINT ["/docker-entrypoint.sh"]
CMD ["python", "-m", "app.main"]
