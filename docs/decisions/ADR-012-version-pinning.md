# ADR-012: Version pinning policy for base images and distro pairs

- Status: Accepted
- Date: 2026-12-13
- Context: fork lab-deployment hardening (see `docs/operations/lab-deployment.md`)

## Context

Research results must be reproducible months later. Two drift sources were
observed:

1. **Base-image tags float.** `node:20-alpine`, `nginx:1.27-alpine`,
   `ros:${ROS_DISTRO}-ros-base`, and `gazebo:${GZ_RELEASE}-full` resolve to
   whatever the registry serves at build time; a rebuild months later can
   silently pull new patch versions (or, for `20-alpine`, a new minor).
   Only `codercom/code-server` is pinned to an exact version today.
2. **Distro pairs are coupled.** ROS 2 and Gazebo releases are tested as
   pairs (Kilted↔Ionic, Jazzy↔Harmonic, …). Running a cross pair
   (e.g. Jazzy + Ionic, as in one long-lived development deployment) works
   for the bridge paths we exercise, but is *not* a combination the CI
   matrix validates, and Fast DDS profile selection (ADR-007) already
   depends on the ROS distro. Unrecorded cross pairs are a reproducibility
   and support hazard.

## Decision

1. **Distro pair is the unit of pinning.** `ROS_DISTRO` and `GZ_RELEASE` in
   `.env` must form a combination listed as validated below. Cross pairs
   are permitted for development but must be recorded in the deployment's
   notes and are not covered by CI.
2. **Validated pairs** (this ADR; extend it when CI covers a new pair):

   | ROS_DISTRO | GZ_RELEASE | Status |
   |---|---|---|
   | `kilted` | `ionic` | validated (upstream default) |
   | `jazzy` | `harmonic` | validated (documented fallback) |
   | `jazzy` | `ionic` | development-only (bridge paths exercised locally; not in CI matrix) |

3. **Base images: pin by tag now, digest on release.** Service images keep
   floating minor tags for development velocity, but release builds must
   record the resolved digests (`docker images --digests` output archived
   with the release notes) so a release can be rebuilt bit-for-bit by
   digest if needed. Exact-version pinning (like code-server's) is
   preferred whenever a service is known to break across patch releases.
4. **Lock the experiment stack.** `ram`-relevant native dependencies
   (slam_toolbox, robot_localization) come from the distro apt repos; the
   distro pin in (1) is their version lock. Do not mix distro apt sources
   inside one image build.
5. **Upgrades are experiments.** Changing the pair requires: rebuild →
   `tests/smoke.sh` → acceptance spot-checks → one SLAM Lab run scored
   against ground truth (the validity-guarded evaluator) before the new
   pair is marked validated here.

## Consequences

- Positive: a deployment's `.env` pair + archived digests fully describe
  its software environment for a paper's methods section.
- Negative: floating-tag rebuilds can still drift between releases; the
  digest archive mitigates but does not eliminate this. Full digest
  pinning in Dockerfiles remains future work, tracked here so it is a
  decision rather than an accident.
- The development machine's Jazzy+Ionic combination is explicitly
  recorded as development-only until CI validates it or it is moved to a
  validated pair.

## Implementation (2026-12-13)

Decision 3 implemented: every base image is now pinned by manifest digest in
its Dockerfile (fixed images) or via a build-arg image ref defaulting to the
validated-pair digest (distro images, whose tag must vary with the distro):

| Image | Pinned ref |
|---|---|
| `node:20-alpine` | `node:20-alpine@sha256:fb4cd12c85ee03686f6af5362a0b0d56d50c58a04632e6c0fb8363f609372293` |
| `nginx:1.27-alpine` | `nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10` |
| `codercom/code-server:4.129.0` | `codercom/code-server:4.129.0@sha256:49d5e176224523b0c924ee35b05c51e9a87f9c170f650ee0f7da05a4581a79ff` |
| `ros:kilted-ros-base` | `ros:kilted-ros-base@sha256:25f70fee3c39a09385cdd25d9007ec14445609f943a73cf72b95000fbb7325f1` |
| `ros:jazzy-ros-base` | `ros:jazzy-ros-base@sha256:c7f97b40c5f31c00622bad14535a1fda6cc4d650f3c4c1b21e898cb68e68f75c` |
| `gazebo:ionic-full` | `ghcr.io/openrobotics/gazebo:ionic-full@sha256:4348352517a94f9ea8588eaee03d5c04f06edfd2ef2a32b4e5b55b756ec4b1a7` |
| `gazebo:harmonic-full` | `ghcr.io/openrobotics/gazebo:harmonic-full@sha256:82843834f1aca32fe832c16a96a87440e9908f39277f7de1e9ae33c53f907703` |

Digests are manifest-list digests resolved from the registries (verified
against locally pulled `ros:jazzy-ros-base`). To bump a pin: resolve the new
digest (`docker buildx imagetools inspect <ref>` or the registry manifest
API), update the Dockerfile/compose default and the table above in one PR,
and re-run the upgrade protocol in decision 5. `ROS_IMAGE_REF` /
`GZ_IMAGE_REF` must match `ROS_DISTRO` / `GZ_RELEASE`; a mismatch fails the
build at the `ros-<distro>-*` apt layer by design.

## References

- ADR-007 (Fast DDS discovery per distro) — the immediate motivation for
  treating the distro as a pinned unit.
- `docs/operations/lab-deployment.md` §6 (update procedure).
