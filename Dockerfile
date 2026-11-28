# Multi-stage uv build. Deps layer is cached separately from the source,
# so code changes don't reinstall the world.
FROM python:3.12-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.12.12 /uv /uvx /bin/

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

# 1. Dependencies only (cached unless pyproject/lock change).
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# 2. The source, then install the project itself (editable so ROOT_DIR = /app).
COPY src ./src
RUN uv sync --frozen --no-dev

# Non-root.
RUN useradd --create-home app && chown -R app /app
USER app

ENV PATH="/app/.venv/bin:$PATH" FORGE_HOST=0.0.0.0 FORGE_PORT=8000
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health').status==200 else 1)"

CMD ["forge", "serve", "--host", "0.0.0.0", "--port", "8000"]
