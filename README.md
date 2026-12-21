---
title: ÜbeROS
description: Browser-accessible ROS development and simulation environment running on Docker Compose.
author: UbeROS Team
ms.date: 2026-07-29
ms.topic: overview
---

## ÜbeROS

> A browser-accessible ROS development and simulation environment on Docker Compose.

![ÜbeROS logo](docs/images/logo.png)

UbeROS delivers a complete, containerized ROS 2 workspace, physics simulator,
browser code editor, terminals, and a canvas window manager, reachable from a
standard web browser with no local install beyond Docker.

See the [contribution guide](CONTRIBUTING.md) to submit changes or report bugs.

![Screenshot of the UbeROS window manager canvas with four panels: Simulator, Terminal, Code Editor, and ROS Status](docs/images/screenshot.png)

## Quick start

The installer generates `.env`, creates a ROS workspace outside the checkout, and
starts the stack:

```bash
./install.sh
```

It asks for the workspace directory, the host port, and the GPU overlay, offering
a default for each. For an unattended setup, pass the answers instead:

```bash
./install.sh --non-interactive --workspace ~/uberos-workspace --port 8080 --gpu none
./install.sh --config answers.conf     # same keys, read from a KEY=VALUE file
./install.sh --learning-packages none  # omit the optional Turtlesim package
```

Re-running it is safe: your `.env` is kept and only the answers you change are
rewritten. `./install.sh --help` lists every flag.

If you would rather wire up `.env` yourself, the stack is still a plain compose
project:

```bash
docker compose up
```

Then open <http://localhost:8080>. The window-manager canvas loads with
Terminal, Code Editor, and ROS Status panels, plus a **Simulators** menu to
launch Gazebo (rendered in the browser via gzweb) or Turtlesim on demand.

To run detached:

```bash
docker compose up -d
```

To stop (volumes are preserved):

```bash
docker compose down
```

To rebuild the full stack and run tests in one line from the repository root:

```bash
docker compose down && docker compose build --parallel && docker compose up -d --remove-orphans && npm test --prefix tests
```

> **Warning:** `docker compose down -v` deletes the named volumes, including your
> ROS workspace build artifacts. Use plain `docker compose down` to keep data.

## Services

| Service | Purpose | Internal ports |
|---|---|---|
| `proxy` | Single ingress (Nginx); the only host-published port | 8080 |
| `frontend` | Svelte + Golden Layout window manager | 3000 |
| `ros` | ROS 2 middleware, rosbridge, ttyd terminals, colcon | 9090, 7681 |
| `gazebo` | Headless `gz sim -s` + gz-launch WebsocketServer (scene-state stream) + `ros_gz` bridge | 9002 |
| `gzweb-client` | Self-hosted gzweb web client (Three.js), served at `/gzweb/` | 3000 |
| `turtlesim` | Turtlesim + Xvfb + x11vnc + noVNC (GUI simulator over VNC) | 5900, 6080 |
| `editor` | code-server on the shared ROS workspace | 8443 |
| `control` | Operational control plane (service reset, simulator launch/stop, config) | 9000 |
| `discovery-server` | Fast DDS discovery (removes multicast dependency) | 11811 |

The simulator services (`gazebo`, `gzweb-client`, `turtlesim`) are always-on and
start with the stack; which simulators the menu offers is gated at runtime by
`UBEROS_SIMULATORS` (see [Simulator selection](#simulator-selection)).
Only the proxy port is published to the host. Backend ports are reachable only
through the proxy.

## Configuration

Settings live in `.env` (committed defaults contain no secrets):

| Variable | Default | Purpose |
|---|---|---|
| `ROS_DISTRO` | `kilted` | ROS 2 distribution (switch to `jazzy` as fallback) |
| `GZ_RELEASE` | empty | ROS-recommended Gazebo release; optional explicit selection |
| `GAZEBO_BASE_IMAGE` | `ros:${ROS_DISTRO}-ros-base` | Base image for the Gazebo source build; must contain the selected ROS distribution |
| `GAZEBO_EXPERIMENTAL` | `0` | Set to `1` to attempt untested ROS/Gazebo combinations |
| `GZ_VENDOR_REF` | empty | Experimental override for the Gazebo vendor Git branch |
| `UBEROS_PORT` | `8080` | Host port for the proxy |
| `UBEROS_WORKSPACE` | `$HOME/uberos-workspace` | Host ROS workspace bind-mounted at `/ros_ws/src` |
| `UBEROS_GPU` | `none` | GPU overlay `install.sh` applies (`none`, `nvidia`, `intel`, `wsl`) |
| `UBEROS_LEARNING_PACKAGES` | `turtlesim` | Optional learning-package images and services selected by the installer (`turtlesim` or `none`) |
| `UBEROS_DOCKER_SOCKET` | `/var/run/docker.sock` | Daemon-host Unix socket mounted by control; `install.sh` detects native rootless Docker when unset |
| `ROS_DOMAIN_ID` | `42` | DDS domain (cross-platform-safe range) |
| `UBEROS_AUTH` | `off` | Set to `basic` to enable proxy authentication |
| `UBEROS_SERVICES` | `ros,gazebo,editor,frontend` | Services the system menu may reset |
| `NPM_REGISTRY` | public npm | npm registry for image builds; point at a proxy in `.env` |

### ROS and Gazebo versions

For source builds, leave `GZ_RELEASE` empty to install the Gazebo release
recommended by ROS: Kilted uses Ionic and Jazzy uses Harmonic. You can also
set the matching release explicitly. Kilted with Harmonic is supported as a
non-default combination and builds its ROS bridge from source, so its build
takes longer. Other combinations are rejected by default.

To attempt an **untested** combination, set `GAZEBO_EXPERIMENTAL=1` along with
`ROS_DISTRO` and `GZ_RELEASE`, then rebuild. For example:

```dotenv
ROS_DISTRO=jazzy
GZ_RELEASE=ionic
GAZEBO_EXPERIMENTAL=1
```

Non-default combinations install Gazebo from OSRF packages and build the ROS
bridge from source. Harmonic, Ionic and Jetty select their matching vendor
branches automatically; for another Gazebo release, set `GZ_VENDOR_REF` to
the corresponding vendor branch. The override applies only to source-built
non-default pairings; see the [Gazebo vendor package guidance](https://gazebosim.org/docs/latest/ros2_gz_vendor_pkgs/#installing-non-default-gazebo-ros-2-pairings-with-vendor-packages).
The selected ROS base, OSRF packages,
vendor branch and `ros_gz` branch must exist and be compatible. Even a
successful build does not guarantee that the bridge or simulator works; verify
the scene and ROS topics. Experimental combinations are unsupported and can
fail to build or run. They may take considerably longer to build.

Existing configurations that set `GZ_RELEASE=ionic` must clear it or change it
to `harmonic` when switching to Jazzy. After changing either setting, rebuild
the source images with `docker compose build` and recreate the services with
`docker compose up -d`.

Release bundles use prebuilt images: changing these build-time settings cannot
change the software inside a published image. Use a source build to select a
different ROS/Gazebo combination.

The **About** dialog shows the running ROS distribution and base package,
Gazebo Sim version, and each service's image information. A Gazebo release
family is inferred from the Sim major version; it is not proof of all installed
Gazebo libraries. The dialog refreshes while open. Older or custom images that
do not report their versions, stopped services, and inaccessible Docker data
are shown as unavailable. Rebuild and recreate the affected services to enable
reporting after upgrading.

### Docker socket access (including WSL)

The control service needs Docker API access for simulator launch/stop and service
restart. The installer detects the daemon type, saves `UBEROS_DOCKER_SOCKET`, and
checks access **from inside the control image** before starting the stack:

| Docker setup | Socket selection |
|---|---|
| Native rootful Docker, including Engine installed directly in WSL | `/var/run/docker.sock` |
| Native rootless Docker, including Engine installed directly in WSL | Active Unix endpoint, usually `/run/user/<uid>/docker.sock` |
| Docker Desktop on Windows with WSL integration, or Docker Desktop on macOS/Linux | `/var/run/docker.sock` inside the daemon VM |

Bind sources resolve on the **daemon host**, which can be a different WSL
distribution or VM. Do not substitute Docker Desktop's client-side socket path
or Windows named pipe. Enable Desktop's WSL integration for your distribution.
GPU overlays do not affect socket selection.

For an existing installation, re-run `./install.sh` to detect and persist the
socket when the setting is empty. Explicit settings are preserved; clear an old
value when switching daemon types. A remote rootless daemon (SSH/TCP) requires
an explicit absolute socket path on that daemon's host. The installer also checks
that the mounted socket reaches the same daemon as the Docker CLI.
In `.env`, use a literal, single-line socket path (optionally quoted); the
installer does not support interpolation for this setting.

For manual Compose startup with native rootless Docker, set the daemon-host
socket in `.env`, for example `UBEROS_DOCKER_SOCKET=/run/user/1000/docker.sock`,
then recreate only control:

```bash
docker compose up -d --no-deps --force-recreate control
# Include your existing -f compose.yaml -f compose.override.wsl.yaml flags if used.
curl -fsS http://localhost:8080/control/simulators
```

Do not use `chmod 666`, privileged containers, or disable Docker isolation to
fix `connect EACCES /var/run/docker.sock`. A successful control healthcheck only
proves HTTP liveness; the installer socket check verifies Docker access.
`--dry-run` stays Docker-free and does not auto-detect the socket.

### Simulators (runtime)

Simulators are launched on demand from the **Simulators** menu and run
concurrently, each as its own container; they survive a browser reload (the
panel reconnects to the still-running simulator). By default both start with the
stack and can be stopped/relaunched from the menu.

| Simulator | Visualization | ROS integration |
|---|---|---|
| **Gazebo** | Browser 3D via `gzweb` (headless `gz sim -s` streams scene state over a WebSocket; no VNC) | `ros_gz` bridge, `/clock` bridged by default |
| **Turtlesim** | noVNC (Xvfb + x11vnc GUI window) | Native ROS 2 node (`/turtle1/cmd_vel`, `/turtle1/pose`) |

All simulators join the shared `ROS_DOMAIN_ID` through the Fast DDS discovery
server (no multicast).

### Simulator selection

Which simulators the menu offers is selected at runtime by a single setting in
`.env` (the default installs and shows **both** Gazebo and Turtlesim):

- `UBEROS_SIMULATORS`: comma-separated registry ids the control plane installs
  and the menu offers. Omit a simulator to exclude it: its menu entry disappears
  and its launch/stop requests are rejected. The simulator services are
  always-on (there are no compose profiles); this setting gates the registry and
  menu, not the build.

| Selection | `UBEROS_SIMULATORS` |
|---|---|
| Both (default) | `gazebo,turtlesim` *(or unset)* |
| Gazebo only | `gazebo` |
| Turtlesim only | `turtlesim` |

Verify the installed set with `curl -s http://localhost:8080/control/simulators`.

### Learning packages

The installer includes the Turtlesim learning package by default. Its image is
published independently as `ghcr.io/jmservera/uberos/learning-turtlesim` and is
selected with `UBEROS_LEARNING_PACKAGES=turtlesim`.

To install the core environment without learning packages, run:

```bash
./install.sh --learning-packages none
```

The installer then skips the Turtlesim image during local builds and release
pulls, omits its service from startup, removes an existing Turtlesim container,
and records `UBEROS_SIMULATORS=gazebo` so the menu exposes only installed
simulators. Re-run with `--learning-packages turtlesim` to add it later.

### GPU acceleration (opt-in)

NVIDIA (Linux + NVIDIA Container Toolkit):

```bash
docker compose -f compose.yaml -f compose.override.gpu.yaml up
```

Intel iGPU/dGPU (native Linux, `/dev/dri` passthrough, see
[docs/specs/03-intel-openvino-research.md](docs/specs/03-intel-openvino-research.md)):

```bash
docker compose -f compose.yaml -f compose.override.intel.yaml up
```

Windows (Docker Desktop / WSL2): the GPU is exposed as `/dev/dxg`, not
`/dev/dri`, so use the WSL overlay (vendor-neutral: Intel/AMD/NVIDIA):

```bash
docker compose -f compose.yaml -f compose.override.wsl.yaml up
```

macOS Docker Desktop has no GPU passthrough; the default software-rendering
path is used there. Load only one GPU overlay at a time.

## Development loop

1. Edit a package in the **Code Editor** panel (`workspace/src/`).
2. In a **Terminal** panel: `cd /ros_ws && colcon build --symlink-install`.
3. `source install/setup.bash`, then `ros2 run <pkg> <node>`.
4. Launch a simulator from the **Simulators** menu (Gazebo web view or
   Turtlesim) and observe the result there and in the **ROS Status** panel.

### Terminal copy and paste

The embedded terminal runs `ttyd` + `tmux`, so clipboard behavior follows both browser and tmux rules:

* Select text with left-click drag to copy from the terminal view.
* Right-click pastes the latest tmux buffer into the active shell.
* To paste from your host clipboard, use your browser/terminal shortcut while the terminal iframe is focused (`Ctrl+Shift+V` on most Linux/Windows setups, `Cmd+V` on macOS).

If a browser blocks clipboard access, use the keyboard shortcut again after granting clipboard permissions for the site.

### SLAM experiments (SLAM Lab panel)

The `ros` service also hosts a small experiment API (`services/experiment/server.py`,
port 9100, routed by the proxy at `/experiment/`). The **SLAM Lab** panel in the
window manager starts/stops TB3 + Nav2 + SLAM Toolbox runs inside the ROS
container, shows the resulting ATE/RPE metrics, lists past runs, and re-evaluates
a saved run's bag offline. Runs are isolated on `ROS_DOMAIN_ID=77` (the stack
itself stays on 42) and write bag/map/TUM/metrics to the `experiment-results`
volume.

```bash
curl -s http://localhost:8080/experiment/api/status
curl -s -X POST -H 'Content-Type: application/json' -d '{"duration":45}' \
  http://localhost:8080/experiment/api/start
curl -s -X POST http://localhost:8080/experiment/api/stop
curl -s -X POST http://localhost:8080/experiment/api/runs/<run_id>/evaluate
```

The runner lives in the ROS workspace at `uberos_slam_tools/scripts/slam_experiment.sh`;
offline re-evaluation of a recorded bag is `ros2 run uberos_slam_tools bag_eval`.

Resource guards: only one experiment runs at a time (a second start is rejected
with 409); a run is force-stopped after `duration + EXPERIMENT_TIMEOUT_GRACE`
(default 180s, TERM then KILL); and results are kept within `EXPERIMENT_MAX_RESULTS`
(default 20 runs), `EXPERIMENT_MAX_RESULT_GB` (default 10GB total) and
`EXPERIMENT_MAX_RESULT_AGE_DAYS` (default 30 days) — oldest runs are removed
first and the newest and running run are always kept. All knobs live in `.env`/compose.

### Measuring install time
UbeROS targets a first run under 5 minutes on a clean host (goal G-001). The
`scripts/benchmark-install.sh` harness runs a fresh non-interactive install and
reports the time to a browser-ready UI, split into acquisition (build or pull
plus start) and health-wait phases:

```bash
sh scripts/benchmark-install.sh --mode local
```

Pass `--target-seconds` to change the threshold, `--enforce` to exit non-zero
when the total exceeds it, and `--cold` to tear down an existing stack first. A
manual `Benchmark — Clean-Host Install` GitHub Actions workflow runs the same
harness on a fresh runner for an authentic cold-start measurement.

## Security

Authentication is off by default for localhost. Before any non-localhost
exposure, enable it (NFR N-05) with no code edits:

```bash
htpasswd -c config/nginx/.htpasswd admin
# set UBEROS_AUTH=basic in .env, then recreate the proxy
docker compose up -d --build proxy control
```

With auth enabled the workspace menu shows a **Logout** action that clears the
stored credentials and forces re-authentication.

## Creating a release

Maintainers can follow the end-to-end release procedure in
[RELEASE.md](RELEASE.md). The [versioning policy](docs/VERSIONING.md) explains
version selection and the supported release-tag format.

## Verifying a release

Release artifacts are signed keyless through GitHub Actions OIDC and the Sigstore
transparency log, so there is no key to distribute. Each published image carries
a GitHub build-provenance attestation, and each release bundle file carries a
cosign signature.

Verify an image attestation with the GitHub CLI:

```bash
gh attestation verify \
  oci://ghcr.io/jmservera/uberos/frontend:0.4.0-beta \
  --repo jmservera/UbeROS
```

Verify a bundle file with cosign, using the `.cosign.bundle` attached to the
release and pinning the release workflow identity and the GitHub OIDC issuer:

```bash
cosign verify-blob \
  --new-bundle-format \
  --bundle uberos-0.4.0-beta.tar.gz.cosign.bundle \
  --certificate-identity-regexp 'https://github.com/jmservera/UbeROS/.github/workflows/release.yml@.*' \
  --certificate-oidc-issuer https://token.actions.githubusercontent.com \
  uberos-0.4.0-beta.tar.gz
```

The SHA-256 `checksums.txt` remains available for a plain integrity check on
hosts without `gh` or `cosign`.

## Platform support

UbeROS currently targets **x86_64** hosts (Linux, Windows via WSL2, and Intel
macOS), including the GPU overlays (`compose.override.{wsl,intel,gpu}.yaml`).

**ARM and Apple-silicon (arm64) are not yet supported.** We plan to cover them in
a later iteration and would welcome help: if you run on **Apple silicon** (M-series)
or other arm64 hardware, please try the stack and report what builds, what fails,
and any image/driver workarounds by opening an issue. Contributions and test
reports for Apple-silicon support are especially appreciated.

## Documentation

- Project brief: [docs/specs/01-Init.md](docs/specs/01-Init.md)
- Research report: [docs/specs/01-Init-research.md](docs/specs/01-Init-research.md)
- PRD (init): [docs/prds/001-uberos-init.md](docs/prds/001-uberos-init.md)
- Simulation & Visualization: [BRD](docs/brds/003-uberos-simulation-visualization-brd.md) · [PRD](docs/prds/003-uberos-simulation-visualization.md)
- Decisions: [docs/decisions/](docs/decisions/)
- Operations (WSL2, multiple ROS2 environments, domain/resource/authentication rules): [English](docs/operations/wsl2-multi-ros-operations.en.md)
- Operations (WSL2, 다중 ROS2·도메인·자원·인증 규칙): [docs/operations/wsl2-multi-ros-operations.md](docs/operations/wsl2-multi-ros-operations.md)
- Physical robot DDS (discovery server and unicast configuration): [English](docs/operations/physical-robot.en.md)
- Physical robot DDS (discovery server·unicast 구성): [docs/operations/physical-robot.md](docs/operations/physical-robot.md)
- SLAM Lab user guide: [English](docs/guides/slam-lab-user-guide.en.html) · [Korean](docs/guides/slam-lab-user-guide.html)
- Beginner project tutorial: [English](docs/guides/beginner-project-tutorial.en.html) · [Korean](docs/guides/beginner-project-tutorial.html)

> **Note:** The primary ROS distribution (Kilted) passed SPIKE-A image and
> package verification. See [ADR-001](docs/decisions/ADR-001-ros-distro.md).
> Current source-build defaults are `ROS_DISTRO=kilted` and an empty
> `GZ_RELEASE`, which selects Ionic. Set `ROS_DISTRO=jazzy` for the
> ROS-recommended Jazzy/Harmonic combination. Gazebo selection is documented
> in [ADR-012](docs/decisions/ADR-012-gazebo-version-selection.md).
