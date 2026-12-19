# The one image for the web chat and the seed job (SPEC-012-R2). Built for linux/arm64 in CI
# (.github/workflows/images.yml). The code keeps the repository's layout under /app, because it finds
# its settings, policy and web page relative to it. No secret goes in: .dockerignore is an allow list.

FROM node:22-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070 AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/index.html web/tsconfig.json web/vite.config.ts ./
COPY web/src ./src
RUN npm run build

FROM ghcr.io/astral-sh/uv:python3.11-bookworm-slim@sha256:4f5d923c9dcea037f57bda425dd209f3ec643da2f0b74227f68d09dab0b3bb36
WORKDIR /app
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PATH=/app/.venv/bin:$PATH \
    SCREEN_MODEL_DIR=/app/.models/screen HOME=/tmp

# The base image lags Debian's security fixes, so take them at build time (ADR-0027). The build is
# then not reproducible; the image is built once and promoted by digest, never rebuilt.
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*
# The system Python's build tools carry fixable findings and nothing uses them: the app runs from
# /app/.venv.
RUN /usr/local/bin/python -m pip uninstall -y setuptools wheel

# Dependencies and models first: they change rarely, so a code change rebuilds only the last layers.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --extra screen --no-install-project

COPY scripts/ops/fetch_screen_models.py scripts/ops/opa_install.py scripts/ops/opa.json scripts/ops/
COPY services/agent/thalam_agent/screen/models.json services/agent/thalam_agent/screen/
RUN python scripts/ops/fetch_screen_models.py "$SCREEN_MODEL_DIR" \
    && python scripts/ops/opa_install.py
ENV HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1

COPY services ./services
RUN uv sync --frozen --no-dev --extra screen
COPY migrations ./migrations
COPY alembic.ini ./
COPY policy ./policy
COPY scripts/ops ./scripts/ops
COPY scripts/dev/fake_service.py ./scripts/dev/
COPY evals/company ./evals/company
COPY infra/modules/azure-guardrails/guardrails.json ./infra/modules/azure-guardrails/
COPY --from=web /web/dist ./web/dist

USER 10001
CMD ["python", "-m", "thalam_gateway"]
