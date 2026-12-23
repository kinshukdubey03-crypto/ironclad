# syntax=docker/dockerfile:1
FROM node:22-bookworm-slim AS web
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS app
ARG RESTIC_VERSION=0.20.0
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    IRONCLAD_HOST=0.0.0.0 \
    IRONCLAD_PORT=8742 \
    IRONCLAD_CONFIG_DIR=/config \
    IRONCLAD_DATA_DIR=/data \
    IRONCLAD_RUNTIME_DIR=/run/ironclad \
    IRONCLAD_ALLOW_REMOTE_BIND=true \
    IRONCLAD_RESTIC_BIN=/usr/local/bin/restic
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl bzip2 ca-certificates tini \
 && rm -rf /var/lib/apt/lists/* \
 && curl -fsSL -o /tmp/restic.bz2 "https://github.com/restic/restic/releases/download/v${RESTIC_VERSION}/restic_${RESTIC_VERSION}_linux_amd64.bz2" \
 && bunzip2 -c /tmp/restic.bz2 > /usr/local/bin/restic \
 && chmod 0755 /usr/local/bin/restic \
 && rm /tmp/restic.bz2 \
 && restic version
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY backend/ ./backend/
COPY backend/alembic.ini ./alembic.ini
RUN pip install --no-cache-dir .
COPY --from=web /build/frontend/dist /app/frontend/dist
RUN mkdir -p /config /data /run/ironclad \
 && chmod 700 /config /data /run/ironclad \
 && useradd --system --uid 10001 --home-dir /data --shell /usr/sbin/nologin ironclad \
 && chown -R ironclad:ironclad /config /data /run/ironclad
USER ironclad
VOLUME ["/config", "/data"]
EXPOSE 8742
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8742/api/v1/health/live', timeout=3)"]
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["ironclad", "serve"]
