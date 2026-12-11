FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY src ./src
# The user's manual (#194): docker-compose.yml passes docs/manual as the "manual" build context.
COPY --from=manual . ./manual
# The fake persona's config (#196): copied into an empty config/ at the first start.
COPY --from=example . ./config.example
RUN uv sync --locked --no-dev

EXPOSE 8000
CMD ["uvicorn", "--factory", "lodestar.main:create_app", "--host", "0.0.0.0", "--port", "8000"]
