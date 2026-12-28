# The Python server with everything it needs, for a Vercel Sandbox: see "Deployment" in README.md.
# The interface is not in it; Vercel serves that.
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --omit=dev --no-audit --no-fund

FROM python:3.12-slim AS python
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential pkg-config libcairo2-dev libpango1.0-dev
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    libcairo2 libpango-1.0-0 libpangocairo-1.0-0 libpangoft2-1.0-0 libgl1 libglib2.0-0 fontconfig \
    fonts-inter fonts-jetbrains-mono fonts-noto-core fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home tutor
COPY --from=web /usr/local/bin/node /usr/local/bin/node
WORKDIR /app
COPY --from=python /app/.venv .venv
COPY --from=web /web/node_modules web/node_modules
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
COPY tutor tutor
# The voice model, so that no visitor waits for its download.
RUN python -c "from tutor import tts; [tts._download(name) for name in tts._FILES]"
COPY server server
COPY web/auth web/auth
COPY web/package.json web/
# The server writes only here.
RUN mkdir outputs && chown tutor outputs
USER tutor
EXPOSE 8420
CMD ["python", "-m", "server"]
