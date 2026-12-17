# Operating Multiple ROS 2 Environments on WSL2

[English](wsl2-multi-ros-operations.en.md) | [한국어](wsl2-multi-ros-operations.md)

These rules apply when UbeROS, remrob-slam-lab, and native ROS 2 coexist on this
PC (Windows + WSL2). The figures were checked in the actual environment.

> **Language options:** the native SLAM Lab panel and standalone `/experiment/`
> web page offer English/Korean selectors. The initial language follows your
> browser locale; an explicit choice is saved when browser storage is available.
> CLI/API diagnostics include both English and Korean.

## 1. Environment summary

| Item | Value |
|---|---|
| Host | Windows 11, Ryzen 5 2600 (6C/12T), RAM 16GB, GTX 1060 3GB |
| WSL2 | Ubuntu 24.04.5, kernel 6.18, WSL2 limit **8GB / 4 vCPU / swap 8GB** (`.wslconfig`) |
| Docker | Native dockerd inside Ubuntu (UbeROS) + Docker Desktop (remrob, etc.) — **separate engines** |
| ROS | Native `/opt/ros/jazzy` + UbeROS container (jazzy) + remrob container (jazzy) |

## 2. ROS domain allocation (most important)

| Domain | Users | Notes |
|---|---|---|
| **42** | UbeROS stack (rosbridge, gazebo bridge, turtlesim), remrob-slam-lab, physical robot | Isolated through the Fast DDS discovery server (11811), but shares a domain with remrob/physical robots |
| **77** | SLAM experiments (`EXPERIMENT_ROS_DOMAIN_ID` default) | Default multicast inside the container; isolated from the stack |

**Rules**
- Always run SLAM experiments on 77. The experiment script unsets
  `ROS_DISCOVERY_SERVER` and `FASTDDS_DEFAULT_PROFILES_FILE` and changes the domain.
- Match the experiment domain to the robot **only when communication with a
  physical robot is needed**, and stop the UbeROS stack and remrob during that
  time (mixing different RMWs in one domain causes topic confusion).
- Even when different stacks run simultaneously, **do not publish duplicate
  `/clock` or `/tf` streams in the same domain** (2 Gazebo instances = 2 clocks).

## 3. Resource budget

- Limit: 8GB RAM / 4 vCPU. **Even idle, a Gazebo simulator uses ~78% of one core**
  (gz sim + bridge).
- Run **only 1 Gazebo instance** at a time:
  - The UbeROS `gazebo` service, or
  - A SLAM experiment (Harmonic inside the ROS container), or
  - A remrob simulation.
- Before an experiment, temporarily stop the service Gazebo with `docker compose stop gazebo`.
- A previous `remrob-e2e` container died with **exit 137** (forced termination/OOM-related).
- If needed, raise `.wslconfig` to 12GB/8CPU, run `wsl --shutdown`, and restart.

## 4. Port map

| Port | Exposure | Service |
|---|---|---|
| 8080 | **Published to host** | UbeROS single ingress (proxy) — UI, `/control/`, `/experiment/`, `/gzweb/`, `/ros`, `/terminal`, `/editor` |
| 8088 | Published to host | remrob code-server (`CODE_SERVER_PORT`) |
| 6080 / 5902 / 8765 | Published to host (when remrob runs) | noVNC / VNC / Foxglove |
| 9090, 7681, 9100, 9000, 9002, 11811 | Internal only | rosbridge, ttyd, experiment API, control, gz WebSocket, discovery |

**Rule**: expose new services through a proxy location rather than publishing
them directly to the host (INV-04 principle). If 8080 conflicts, adjust both
`UBEROS_PORT` (UbeROS) and `CODE_SERVER_PORT` (remrob).

## 5. Authentication and external exposure

- `UBEROS_AUTH=off` is the default and assumes **localhost-only** access. The
  `/experiment/` API inherits the same policy through the proxy (without
  authentication, anyone on the LAN can start experiments).
- Before exposing beyond localhost (VPN/LAN), you must:
  ```bash
  htpasswd -c config/nginx/.htpasswd admin
  # After setting UBEROS_AUTH=basic in .env
  docker compose up -d --build proxy control
  ```
- remrob's noVNC (6080/VNC 5902) uses its own password and must not be exposed to
  public networks. Use an SSH tunnel/Tailscale for remote access.

## 6. Results and data retention

- Experiment results are stored in the `experiment-results` volume (`/results`).
  Retention is limited by count, `EXPERIMENT_MAX_RESULTS` (default 20); total
  size, `EXPERIMENT_MAX_RESULT_GB` (default 10GB); and age,
  `EXPERIMENT_MAX_RESULT_AGE_DAYS` (default 30 days). Old runs are automatically
  deleted first (the latest run and active run directories are always preserved).
- Runtime is limited to `duration + EXPERIMENT_TIMEOUT_GRACE` (default 180 seconds);
  exceeding it triggers TERM→KILL cleanup.
- Bags can grow to hundreds of MB. Once analysis is complete, reevaluate with
  `bag_eval`, then clean up the volume:
  `docker exec uberos-ros-1 rm -rf /results/<run_id>`
- **`~/ros2_ws` and `~/slam_datasets` belong to the remrob container user (GID 2000)**.
  These are shared directories using setgid+ACL; do not delete them or change ownership.
- `docker compose down -v` also deletes the ROS workspace volume. Shut down without `-v`.

## 7. Separate Docker engines

- dockerd inside Ubuntu: **UbeROS stack runs continuously** (default context `default`).
- Docker Desktop: remrob code-server, freshrss, cincout, etc. **only when needed**
  (`desktop-linux` context).
- The two engines **do not share images, volumes, or networks**.
- In WSL, `docker` points to the Ubuntu engine by default, while `docker.exe`
  points to Windows (Docker Desktop). Do not confuse the targets.

**Stop Docker Desktop when idle (automatic startup is disabled)**
```powershell
docker desktop status    # Status
docker desktop stop      # Stop when idle (stops remrob/freshrss and other containers)
docker desktop start     # Start when needed (restores containers with restart: unless-stopped)
```
Docker Desktop's "Start Docker Desktop when you sign in" option is off, so after
a reboot, start it with `docker desktop start` only when needed.
Running both engines' WSL2 VMs duplicates memory usage on the 16GB host; keep
Desktop off when using only UbeROS.

## 8. Version policy

- UbeROS `.env` pins `ROS_DISTRO=jazzy` and `GZ_RELEASE=ionic`.
  Compose defaults to kilted, so **do not run `docker compose up` without `.env`**.
- gz versions differ by container: `gazebo` service = Ionic 9.6, ROS container =
  Harmonic 8.15. Do not connect the two simulators to the same ROS graph/domain.

## 9. Incident response

| Symptom | Action |
|---|---|
| Experiment keeps running after a stop request | The API cleans up with SIGKILL after 30 seconds. Check immediately: `docker exec uberos-ros-1 pgrep -af "slam_experiment\|gz sim"` |
| Experiment does not start (409) | Already running or workspace not built. Check `curl -s localhost:8080/experiment/api/status`, then `colcon build --symlink-install --packages-select uberos_slam_tools` |
| Panel/API unresponsive | `docker compose restart ros` (terminates any running experiment) |
| Resource shortage/OOM | Stop the running simulator, check `docker stats`, and use `wsl --shutdown` if needed |

## 10. Checklist

**Before experiments**: at most 1 Gazebo instance · check `free -h` · domain 77 · free space in results volume
**Before external exposure**: `UBEROS_AUTH=basic` · htpasswd configured · 8088/6080/5902 not exposed · use VPN
**After shutdown**: check for leftover experiment processes · clean up bags · `docker compose down` (no `-v`)
