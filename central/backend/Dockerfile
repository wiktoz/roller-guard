FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app ./app
COPY entrypoint.sh /entrypoint.sh
RUN useradd --system --uid 10001 rg && mkdir /data && chown rg /data
EXPOSE 8000
# entrypoint.sh kopiuje sekrety i przechodzi na użytkownika rg (setpriv)
ENTRYPOINT ["/bin/sh", "/entrypoint.sh"]
