FROM node:24-bookworm-slim@sha256:dc26ae92c9fb15cf6b1d63e20f0944b2efe0f115b20e00be48fb23fceb061c54 AS frontend
WORKDIR /src
COPY apps/web/package*.json ./
RUN npm ci
COPY apps/web/index.html apps/web/tsconfig.json apps/web/vite.config.ts ./
COPY apps/web/src ./src
ARG VITE_BOT_USERNAME
RUN npm run build

FROM caddy:2-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0 AS web
COPY docker/Caddyfile /etc/caddy/Caddyfile
COPY --from=frontend /src/dist /srv

FROM python:3.14-slim-bookworm@sha256:3fe1a0b6c2d6b2ebb572906cdabeca75aeb558c0c17db5ffefbcf8094871c32b AS backend
WORKDIR /app
RUN pip install --no-cache-dir uv==0.11.14
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY alembic.ini ./
COPY apps/api apps/api
COPY apps/bot apps/bot
COPY packages packages
USER 65534:65534
CMD ["uvicorn", "apps.api.main:app", "--host", "0.0.0.0", "--no-proxy-headers", "--no-access-log", "--limit-concurrency", "160"]
