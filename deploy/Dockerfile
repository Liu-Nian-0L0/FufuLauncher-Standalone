# Build context: repository root.
#   docker build -f deploy/Dockerfile -t fufu-standalone-api:local .
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    FUFU_BIND_HOST=0.0.0.0 \
    FUFU_BIND_PORT=8080 \
    FUFU_DATA_DIR=/app/data \
    FUFU_PUBLIC_BASE_URL=http://127.0.0.1:8765

WORKDIR /app

RUN groupadd --gid 10001 fufu \
    && useradd --uid 10001 --gid 10001 --no-create-home --home-dir /app --shell /usr/sbin/nologin fufu \
    && mkdir -p /app/data \
    && chown -R 10001:10001 /app

# Standard library only: no third-party packages are installed at build time.
COPY server/ /app/

USER 10001:10001
EXPOSE 8080

# The healthcheck GETs http://127.0.0.1:8080/healthz with urllib (stdlib only).
HEALTHCHECK --interval=10s --timeout=5s --start-period=3s --retries=5 \
    CMD ["python", "/app/healthcheck.py"]

CMD ["python", "-m", "fufu_server"]
