# ADR-003: Terminal Transport

- Status: Accepted — Implemented
- Implementation: `services/ros`, `services/gazebo`, and `services/turtlesim` (ttyd + tmux via `services/terminal`); terminal ports stay internal
- Date: 2026-07-17
- Deciders: jmservera (product), Switch (technical)
- Related: PRD U-D3, research R7

## Context

Browser terminals must reach shells in the ROS container. A `docker exec`-based
design would require mounting `/var/run/docker.sock`, effectively granting
root-on-host. Candidates were ttyd inside the ROS container, a custom
xterm.js + node-pty bridge, and SSH via Apache Guacamole.

## Decision

Use **ttyd running inside the `ros` container**. It provides a WebSocket PTY
with bundled xterm.js, needs no Docker socket exposure, and requires minimal
custom code. Each browser connection gets an independent shell (F-05).

## Consequences

- No Docker socket exposure; terminal ports stay internal behind the proxy.
- The pinned ttyd binary is selected per architecture via `TARGETARCH` to avoid
  an arm64/x86_64 mismatch (research RISK-7).
- Guacamole/SSH remains an option only if enterprise access control is needed
  later.

## Implementation update (2026-12-21)

The same container-local transport also provides Gazebo and Turtlesim
terminals. Each target runs its own supervised ttyd server and tmux sessions;
the proxy exposes fixed routes for the simulator terminals while preserving the
existing ROS route. No terminal container needs Docker socket access, and no
terminal port is published on the host.

New shells source the target's ROS distribution and, when present, the ROS
workspace or Gazebo bridge overlay. A panel retains its target and tmux session
across reconnects and pop-outs while the target container is running. Stopping
or restarting that container ends its sessions.
