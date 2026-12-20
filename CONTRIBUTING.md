# Contributing to UbeROS

Thanks for your interest in ÜbeROS, a browser-accessible ROS 2 development and
simulation environment on Docker Compose. This guide explains how to propose
changes that are easy to review and merge.

## Getting started

```bash
git clone https://github.com/jmservera/UbeROS.git
cd UbeROS
./install.sh            # guided; add --non-interactive for scripted setups
```

The installer builds and starts the stack with the selected GPU overlay. It
publishes only the proxy port (`UBEROS_PORT`, default 8080). To rebuild and
recreate a service, use the same Compose files as the installer. For example,
to rebuild `ros` with no GPU overlay:

```bash
docker compose -f compose.yaml up -d --build ros
docker compose -f compose.yaml logs -f ros
```

For an NVIDIA, Intel, or WSL GPU installation, add the corresponding
`-f compose.override.gpu.yaml`, `-f compose.override.intel.yaml`, or
`-f compose.override.wsl.yaml` to both commands. Replace `ros` with the
service you changed.

## Development rules

- **One concern per PR.** Small, focused changes merge fastest. If a fix needs
  a refactor first, split it.
- **Keep compose valid.** `docker compose config -q` must pass, and rendered
  output (`docker compose config`) is a useful review artifact for
  `compose.yaml` changes.
- **Respect the single-ingress security model.** Only the proxy may publish a
  host port. New backends join `ros_net`/`web_net` and are reached through the
  proxy (see the INV-04 note in `compose.yaml`).
- **Distro pairs are coupled.** Check compatibility when changing
  `ROS_DISTRO`/`GZ_RELEASE`; add tests covering a new pair in the same PR
  (see `.env.example` for the defaults).
- **No secrets, ever.** The root `.gitignore` ignores `.env` and `.env.*`
  except `.env.example` and `.env.template`; backups elsewhere may not be
  ignored. Never commit credentials, including in templates.
- **Shell scripts** under `scripts/` and `services/` should stay
  `bash -u`-safe and fail loudly: quote variables, avoid `$VAR` surprises in
  non-interactive shells, and prefer explicit paths over `cd` assumptions.

## Testing

Before opening a PR, run the checks relevant to your changes. The smoke and
acceptance tests require a running stack and Node.js 18 or later:

```bash
# Full stack smoke (health + proxy routes)
node tests/smoke.mjs            # or bash tests/smoke.sh

# Acceptance suite (Playwright; needs the full stack up)
npm ci --prefix tests
npm test --prefix tests
```

Both Node-based checks default to port 8080. If you selected another proxy
port in the installer, pass it to the test process explicitly. For example:

```bash
UBEROS_PORT=8081 node tests/smoke.mjs
UBEROS_PORT=8081 npm test --prefix tests
```

See the [test guide](tests/README.md) for acceptance-test prerequisites and
other ways to set the base URL.

CI also runs lint/build, installer-mode and integration workflows on
`ubuntu-latest`; the clean-host install benchmark in
`benchmark-install.yml` is run manually. If your change is Gazebo/ROS-integration heavy,
say in the PR body exactly which world/distro/driver combination you ran.

## Pull request checklist

Use the PR template. In particular:

- Describe the **problem first**, then the fix. Link the issue if one exists.
- State how you **tested** it (commands + outcome). For runtime checks, give
  the Compose mode (`local` or `release`), distro pair, GPU overlay, and host
  OS. If a check does not apply, explain why.
- Call out user-visible changes such as new env vars (document them in
  `.env.example`), changed defaults, and resource limits. Keep host ingress
  proxy-only.
- Keep generated files (build outputs, `compose.release.yaml`, test results)
  out of the commit.

## Reporting bugs

Open an issue with the UbeROS version or commit, steps to reproduce, and
what you expected versus what happened. Include the affected service, host OS,
Docker version, `ROS_DISTRO`/`GZ_RELEASE`, and GPU overlay
(`none|nvidia|intel|wsl`). Include a relevant `docker compose logs` excerpt
if available, with credentials and other sensitive values redacted.

## Code style

- Match the surrounding file. Shell: `set -uo pipefail` where the file uses
  it. Python: stdlib-first, no new dependencies without discussion.
  TypeScript/Svelte: follow the existing frontend conventions.
- Comments should record *why* (constraints, observed failures), not narrate
  the code. This codebase's comments are intentionally dense with rationale —
  please keep them that way.

## License

By contributing you agree your work is distributed under the MIT License
(see `LICENSE`).
