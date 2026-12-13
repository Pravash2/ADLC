# Runs v2's lint, type check and tests in a clean Linux container.
# Build from v2/:  docker build -f docker/test.Dockerfile -t adlc-v2-test .
FROM python:3.12-slim

# Copy the uv binary from its official image. Same version as on the host.
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /usr/local/bin/uv

# Use the image's Python; never download another one.
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy

RUN useradd --create-home --uid 1000 app && install -d -o app -g app /app
USER app
WORKDIR /app

# Dependencies first, so this layer is cached until the lockfile changes
# (like copying package.json before the source in a Node image).
COPY --chown=app:app pyproject.toml uv.lock .python-version ./
RUN uv sync --locked --no-install-project

# Then the source, and install our own package.
COPY --chown=app:app src ./src
COPY --chown=app:app tests ./tests
COPY --chown=app:app config ./config
RUN uv sync --locked

# --no-sync: run with what was built, so nothing is fetched at run time.
CMD ["sh", "-c", "uv run --no-sync ruff check . && uv run --no-sync ruff format --check . && uv run --no-sync mypy src && uv run --no-sync pytest -q"]
