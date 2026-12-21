FROM alpine:3.25@sha256:deacde40308b959536d03736c06b3d40e090189155a25fe244ec5c606cf9dc2e AS base

WORKDIR /app
# Set environment variables for non-interactive installs and minimal locale
ENV LANG=C.UTF-8

# Update and install basic packages for a low resource machine
RUN apk update && \
    apk upgrade && \
    apk add --no-cache \
        bash \
        curl \
        tini \
        curl \
        coreutils \
        git

# Set tini as the init system to handle PID 1
ENTRYPOINT ["/sbin/tini", "--"]

# uv from its official image, pinned by digest so a build can't pick up a
# different binary than the one reviewed (#1848)
COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /uvx /usr/local/bin/

COPY .python-version .

RUN uv venv

FROM base AS builder

COPY . .

RUN uv sync

# Build the project (produces dist/*.whl)
RUN uv build

FROM base AS runner

COPY --from=builder /app/dist/*.whl /app/

RUN uv pip install /app/*.whl

# Listen on every interface so a published port reaches the server. A non-loopback
# address needs MCP_SERVER_TOKEN, so a container started without one refuses to
# start instead of serving unauthenticated.
ENV HOST=0.0.0.0

CMD ["uv", "run", "mcp-gee-sweet", "--transport", "sse"]
