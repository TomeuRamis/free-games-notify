FROM python:3.13-slim@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f

COPY --from=ghcr.io/astral-sh/uv:0.13.7@sha256:96f40d3904aad8d0bd010539001d36c8e2188b981e1334471a90c4a1d93bb490 /uv /bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/data

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src

# Unprivileged user; owns only the data directory.
RUN useradd --uid 1000 --no-create-home bot && install -d -o bot -g bot /data
USER bot
VOLUME /data
WORKDIR /app/src
CMD ["/app/.venv/bin/python", "main.py"]
