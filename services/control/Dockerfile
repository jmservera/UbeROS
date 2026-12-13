# UbeROS control service — the operational control plane behind /control/.
# Mounts the Docker socket to restart individual services (BR-007). Kept tiny
# and dependency-free: it talks to the Docker Engine API over the unix socket
# using only the Node standard library.
# Pinned by digest (ADR-012); bump deliberately, not on rebuild.
FROM node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293

# OCI provenance labels. UBEROS_VERSION defaults to `dev` for local builds and
# is overridden at release time (FR-A5). See docs/VERSIONING.md.
ARG UBEROS_VERSION=dev
LABEL org.opencontainers.image.version="${UBEROS_VERSION}" \
      org.opencontainers.image.title="uberos-control" \
      org.opencontainers.image.source="https://github.com/jmservera/UbeROS"

WORKDIR /app
COPY package.json ./
COPY server.js simulators.js ./

# No dependencies to install (stdlib only); npm ci is skipped intentionally.

ENV CONTROL_PORT=9000
EXPOSE 9000

# Liveness for compose: the control service reports its own health.
HEALTHCHECK --interval=10s --timeout=5s --retries=5 --start-period=5s \
  CMD wget -q -O - http://127.0.0.1:9000/health >/dev/null || exit 1

# Runs as root so it can open the bind-mounted Docker socket, whose group GID is
# host-specific. The container is on the internal network only and its API is
# restricted to a fixed service allowlist (see server.js).
CMD ["node", "server.js"]
