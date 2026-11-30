# Workspace image: locked React build, then the locked Python app. One image runs web and worker.
# Tags are pinned; pin digests too after the first reviewed pull (DEPLOY-WORKSPACE.md, "Gaps").

# 1. Frontend from the checked-in package-lock.json only. Install scripts are disabled
#    (the only scripted package in the lock is macOS-only fsevents).
FROM node:22.12.0-bookworm-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY frontend/ ./
RUN npm run build && test -f /build/src/forge_resume/web_dist/index.html

# 2. Python dependencies (cached unless pyproject/lock change), then the source.
FROM python:3.12.8-slim-bookworm AS app
COPY --from=ghcr.io/astral-sh/uv:0.12.12 /uv /uvx /bin/
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY --from=frontend /build/src/forge_resume/web_dist ./src/forge_resume/web_dist
# Fail the build rather than silently serving the legacy UI.
RUN test -f src/forge_resume/web_dist/index.html && uv sync --frozen --no-dev

# 3. Non-root runtime. /data is the only writable path besides tmpfs; the volume inherits this owner.
RUN groupadd --gid 10001 app \
 && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app \
 && mkdir -p /data && chown 10001:10001 /data && chmod 0700 /data
USER 10001:10001
ENV PATH="/app/.venv/bin:$PATH" FORGE_DATA_DIR=/data PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status==200 else 1)"

CMD ["sh", "-c", "umask 077 && exec forge serve --host 0.0.0.0 --port 8000"]
