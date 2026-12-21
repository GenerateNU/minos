FROM node:24.14.0-bookworm-slim AS web
WORKDIR /web
ENV NEXT_TELEMETRY_DISABLED=1
COPY apps/web/package.json apps/web/pnpm-*.yaml ./
RUN npm install -g pnpm@12.23.0 && pnpm install --frozen-lockfile
COPY apps/web/ .
RUN pnpm build

FROM python:3.12.12-slim-bookworm AS api
COPY --from=ghcr.io/astral-sh/uv:0.9.24 /uv /bin/uv
WORKDIR /srv/api
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.12.12-slim-bookworm
WORKDIR /srv/api
ENV PATH="/srv/api/.venv/bin:$PATH" MINOS_ENV=production PORT=10000 \
    NEXT_TELEMETRY_DISABLED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=api /srv/api/.venv .venv
COPY apps/api/ .
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY --from=web /web/.next/standalone /srv/web
COPY --from=web /web/.next/static /srv/web/.next/static
COPY --from=web /web/public /srv/web/public
COPY ops/start.py .
RUN --mount=type=bind,target=/context test -z "$(find /context -name '.env*' -o -path '*/templates/private' -o -name e2e_app.py)"
USER 10001:10001
EXPOSE 10000
CMD ["python", "start.py"]
