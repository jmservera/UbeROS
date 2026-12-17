## Problem

<!-- What breaks, is missing, or is misleading today? Link the issue if one exists. -->

## Fix

<!-- What does this PR change, and why this way? One concern per PR, please. -->

## Testing

<!-- Commands you ran and their outcomes. Include your environment:
     host OS, Docker version, ROS_DISTRO / GZ_RELEASE pair, GPU overlay. -->

- [ ] `docker compose config -q` passes
- [ ] Smoke test (`node tests/smoke.mjs`) passes, or the Testing section above explains why not
- [ ] Relevant unit/acceptance tests pass (name them)

## Release-impact checklist

- [ ] No new host-published ports (proxy-only ingress preserved)
- [ ] New/changed env vars documented in `.env.example`
- [ ] No secrets or local `.env` backups in the diff
- [ ] Generated files (build outputs, `compose.release.yaml`, test results) excluded
- [ ] Distro pair is a validated combination (or CI now covers the new pair)
