# Build stage: resolve and install into a self-contained venv with uv.
FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

COPY src ./src
COPY README.md ./
RUN uv sync --frozen --no-dev

# Runtime stage: slim Python plus git (the deliverable adapter shells out to it).
FROM python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 ingot

COPY --from=build --chown=ingot:ingot /app /app
ENV PATH="/app/.venv/bin:$PATH"

USER ingot
WORKDIR /work

ENTRYPOINT ["ingot"]
CMD ["--help"]
