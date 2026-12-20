# Creating a release

This runbook is for UberOS maintainers. GitHub Actions builds and publishes
release artifacts; do not build or publish them locally.

## Before you start

1. Choose the next version using the [versioning policy](docs/VERSIONING.md).
   During the `0.x` phase, breaking changes bump `MINOR`; backward-compatible
   features and fixes bump `PATCH`. The `v0.4.0` product GA designation does
   not establish a backward-compatibility guarantee; `1.0.0` is the first
   compatibility-guaranteeing release.
2. Record the proposed version and the reason for the increment in the release
   pull request. Get that version reviewed before creating a tag.
3. Use a release tag in the form `vMAJOR.MINOR.PATCH` with an optional SemVer
   pre-release suffix, such as `v0.5.0` or `v0.5.0-rc.1`. The version after `v`
   becomes an OCI image tag, so it must be at most 128 characters and cannot
   include SemVer build metadata (`+build`).

## Prepare and push the tag

1. Check out the reviewed release commit and work from the repository root. The
   helper requires a clean working tree and a configured `origin` remote:

   ```sh
   git status --short
   git remote get-url --push origin
   ```

   Confirm `origin` pushes to `jmservera/UbeROS`, not a fork. The helper checks
   that `origin` exists but does not check where it points.

2. Run the helper with the full `v`-prefixed tag:

   ```sh
   sh scripts/release.sh v0.5.0
   ```

   The helper validates the tag, refuses dirty worktrees and existing tags,
   creates an annotated local tag at `HEAD`, and prints the exact command to
   push it. It does not push or publish anything.

3. Inspect the prepared tag and confirm it points at the reviewed commit:

   ```sh
   git show v0.5.0
   git cat-file -t refs/tags/v0.5.0
   ```

   The second command should print `tag`, confirming the tag is annotated. Git
   tag signing is not required by the release workflow.

4. Only when the tag and commit are correct, run the push command printed by the
   helper. For example:

   ```sh
   git push origin refs/tags/v0.5.0
   ```

   Push only this tag; do not use `git push --tags`. Pushing the tag starts
   `.github/workflows/release.yml`.

## Monitor publication and verify completion

The workflow runs a tag-validation preflight before building images. The release
jobs then:

1. Build and publish the eight `linux/amd64` service images to GitHub Container
   Registry. Pre-release tags also update the moving `:beta` image tag.
2. Generate and validate the pinned `compose.release.yaml`.
3. Assemble the release bundle, checksums, release notes, and signatures, then
   create or update the GitHub Release.
4. Run `verify-signing` against the published image provenance and bundle
   signature.

Consider a release complete only when **every job**, including
`verify-signing`, is green. The GitHub Release and its assets can appear before
the final verification job finishes or when that job fails; visibility alone is
not proof that the release passed.

The workflow publishes versioned container images to GitHub Container Registry.
The GitHub Release includes `.tar.gz` and `.zip` bundle archives with
`compose.release.yaml`, installer/configuration files, checksums, and release
notes, plus cosign signature bundles. Image provenance is attached to the
container images. See
[Verifying a release](README.md#verifying-a-release) for consumer verification
commands and [ADR-011](docs/decisions/ADR-011-release-signing.md) for the
signing contract. Artifact signatures do not make the Git tag itself signed.

## If something fails

Inspect the failed job and its logs before treating the release as complete. A
transient runner failure may be handled by rerunning the affected workflow job.
If a code or workflow defect requires a change, prepare a new reviewed release
version after the fix. Never force-move, delete, or recreate a tag that has
already been pushed; release tags are immutable.
