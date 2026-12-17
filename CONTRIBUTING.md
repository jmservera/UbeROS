# Contributing to UbeROS

Thanks for your interest in ÜbeROS, a browser-accessible ROS 2 development and
simulation environment on Docker Compose. This guide explains how to propose
changes that are easy to review and merge.

## Getting started

```bash
git clone https://github.com/jmservera/UbeROS.git
cd UbeROS
./install.sh            # guided; add --non-interactive for scripted setups
docker compose up -d    # or use the services you changed, see below
```

The stack publishes only the proxy port (`UBEROS_PORT`, default 8080). For
iterating on a single service, rebuild and recreate just it:

```bash
docker compose up -d --build <service>
docker compose logs -f <service>
```

## Development rules

- **One concern per PR.** Small, focused changes merge fastest. If a fix needs
  a refactor first, split it.
- **Keep compose valid.** `docker compose config -q` must pass, and rendered
  output (`docker compose config`) is a useful review artifact for
  `compose.yaml` changes.
- **Respect the single-ingress security model.** Only the proxy may publish a
  host port. New backends join `ros_net`/`web_net` and are reached through the
  proxy (see the INV-04 note in `compose.yaml`).
- **Distro pairs are coupled.** Change `ROS_DISTRO`/`GZ_RELEASE` only to a
  validated pair, or teach CI the new pair in the same PR
  (see `.env.example` for the distro-pair defaults).
- **No secrets, ever.** `.env` is gitignored, but `.env.*` backups are not;
  never commit them. Templates (`.env.example`, `.env.template`) must never
  contain real credentials.
- **Shell scripts** under `scripts/` and `services/` should stay
  `bash -u`-safe and fail loudly: quote variables, avoid `$VAR` surprises in
  non-interactive shells, and prefer explicit paths over `cd` assumptions.

## Testing

Before opening a PR, run what you touched:

```bash
# Full stack smoke (health + proxy routes)
node tests/smoke.mjs            # or tests/smoke.sh

# SLAM toolkit unit/edge tests (no ROS needed)
PYTHONPATH=tools/uberos_slam_tools python3 tools/uberos_slam_tools/test/test_eval_slam.py
PYTHONPATH=tools/uberos_slam_tools python3 tools/uberos_slam_tools/test/test_eval_slam_edge.py

# Acceptance suite (Playwright; needs the full stack up)
npm ci --prefix tests
npm test --prefix tests -- --grep <area>
```

CI also runs lint/build, installer-mode and integration workflows on
`ubuntu-latest`; a clean-Host install is covered by
`benchmark-install.yml`. If your change is Gazebo/ROS-integration heavy,
say in the PR body exactly which world/distro/driver combination you ran.

## Pull request checklist

Use the PR template. In particular:

- Describe the **problem first**, then the fix. Link the issue if one exists.
- State how you **tested** it (commands + outcome). "Works on my machine"
  needs the machine: distro pair, GPU overlay, host OS.
- Call out anything user-visible: new ports, new env vars (document them in
  `.env.example`), changed defaults, resource limits.
- Keep generated files (build outputs, `compose.release.yaml`, test results)
  out of the commit.

## Reporting bugs

Open an issue with: host OS + Docker version, `ROS_DISTRO`/`GZ_RELEASE`,
GPU overlay (`none|nvidia|intel|wsl`), the service involved, and the relevant
`docker compose logs <service>` excerpt. For SLAM-accuracy reports, attach the
run's `metrics.md` and say which driver/world/duration produced it — and
check the `valid` field first: a static trajectory scores ~0 error by
construction and is flagged invalid by the evaluator.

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
