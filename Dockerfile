# Read-only P6 XER analysis over MCP. Serves streamable HTTP on port 8000 by default;
# run with `--transport stdio` (and `docker run -i`) for a stdio client.
FROM python:3.12-slim AS build
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy
RUN pip install --no-cache-dir uv
WORKDIR /src
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim
COPY --from=build /opt/venv /opt/venv
RUN useradd --system --create-home --uid 10001 p6xer && mkdir /data && chown p6xer /data
USER p6xer
ENV PATH="/opt/venv/bin:$PATH" \
    P6XER_TRANSPORT=streamable-http \
    P6XER_HOST=0.0.0.0 \
    P6XER_PORT=8000
WORKDIR /data
VOLUME /data
EXPOSE 8000
ENTRYPOINT ["p6xer-mcp-server"]
