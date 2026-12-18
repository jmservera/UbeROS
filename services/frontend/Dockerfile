# UbeROS frontend SPA (Svelte + Golden Layout v2).
# Multi-stage build: Vite compiles the app, then nginx serves the static output
# on :3000. See WP-9 in docs/specs/01-Init-research.md.

# --- build stage ---
# Pinned by digest (ADR-012).
FROM node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293 AS build
# npm registry is configurable so corporate/internal proxies stay out of the
# repo. Default is the public registry; override via the NPM_REGISTRY build arg
# (wired from .env through compose.yaml).
ARG NPM_REGISTRY=https://registry.npmjs.org/
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm config set registry "$NPM_REGISTRY" && npm ci
COPY . .
RUN npm run build

# --- serve stage ---
# Pinned by digest (ADR-012).
FROM nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10
# OCI provenance labels on the shipped runtime image. UBEROS_VERSION defaults to
# `dev` for local builds and is overridden at release time (FR-A5). See
# docs/VERSIONING.md.
ARG UBEROS_VERSION=dev
LABEL org.opencontainers.image.version="${UBEROS_VERSION}" \
      org.opencontainers.image.title="uberos-frontend" \
      org.opencontainers.image.source="https://github.com/jmservera/UbeROS"
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 3000
