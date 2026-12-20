## Problem

<!-- What breaks, is missing, or is misleading today? Link the issue if one exists. -->

## Fix

<!-- What does this PR change, and why this way? One concern per PR, please. -->

## Testing

<!-- List the commands you ran and their outcomes. For runtime checks, include
     the Compose mode (local or release), GPU overlay, host OS, Docker version,
     and ROS_DISTRO / GZ_RELEASE pair. Explain unchecked items: not applicable
     (for example, docs-only changes), not run, or failed. -->

- [ ] `docker compose config -q` passes
- [ ] Smoke test (`node tests/smoke.mjs`) passes
- [ ] Relevant unit/acceptance tests pass (name them)

## Release-impact checklist

- [ ] Only the proxy publishes a host port
- [ ] New/changed env vars documented in `.env.example`
- [ ] No secrets or local `.env` backups in the diff
- [ ] Generated files (build outputs, `compose.release.yaml`, test results) excluded
- [ ] Any changed ROS/Gazebo distro pairing is compatible and tested
