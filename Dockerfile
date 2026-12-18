FROM node:24-alpine AS frontend-build

WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-trixie AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

LABEL org.opencontainers.image.title="PartStow" \
      org.opencontainers.image.description="Self-hosted electronics parts, inventory, BOM, and procurement manager" \
      org.opencontainers.image.version="1.1.0"

RUN apt-get update \
    && apt-get install -y --no-install-recommends postgresql-client \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin partstow

WORKDIR /app
COPY backend/requirements.lock ./requirements.lock
RUN python -m pip install --no-cache-dir -r requirements.lock
COPY backend/pyproject.toml ./pyproject.toml
COPY backend/app ./app
COPY backend/alembic.ini ./alembic.ini
COPY backend/migrations ./migrations
RUN python -m pip install --no-cache-dir --no-deps .

COPY --from=frontend-build /build/frontend/dist /app/frontend/dist
COPY docker/entrypoint.sh /usr/local/bin/partstow-entrypoint
RUN chmod 0755 /usr/local/bin/partstow-entrypoint \
    && mkdir -p /data \
    && chown -R partstow:partstow /app /data

USER partstow
ENV PARTSTOW_DATA_DIR=/data \
    PARTSTOW_FRONTEND_DIST=/app/frontend/dist

EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/v1/health/ready', timeout=3)"]

ENTRYPOINT ["/usr/local/bin/partstow-entrypoint"]
