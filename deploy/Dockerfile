# syntax=docker/dockerfile:1
# SNC production image (SPEC v0.11 §7): one process serves /api and the SPA build.
# Build context = repo root (needs backend/ and frontend/):  see deploy/README.md.

# --- SPA -------------------------------------------------------------------
FROM node:26-bookworm-slim AS spa
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json frontend/.npmrc ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# Build-time flag (SPEC §4): Google sign-in is off this iteration.
ENV PUBLIC_GOOGLE_ENABLED=false
RUN npm run build

# --- Python deps -----------------------------------------------------------
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS py
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-editable

# --- Runtime ---------------------------------------------------------------
FROM python:3.12-slim-bookworm
RUN useradd --system --uid 10001 --home /app snc
WORKDIR /app
COPY --from=py /app/.venv /app/.venv
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
COPY --from=spa /src/frontend/build /app/spa
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    SNC_SPA_DIR=/app/spa
USER snc
EXPOSE 8080
# Exactly one worker: rate limiters and relay health are in-process (SPEC §4); see fly.toml.
CMD ["uvicorn", "snc.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1", "--no-server-header"]
