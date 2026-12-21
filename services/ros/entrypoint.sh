#!/usr/bin/env bash
# UbeROS ROS container entrypoint.
# Sources the ROS environment and the workspace overlay (if built), then starts
# ttyd (browser terminals) alongside rosbridge (browser <-> ROS graph).
set -euo pipefail

# ROS setup scripts reference unbound variables (e.g. AMENT_TRACE_SETUP_FILES),
# so relax nounset while sourcing them, then restore it.
set +u
# shellcheck source=/dev/null
source "/opt/ros/${ROS_DISTRO}/setup.bash"
if [ -f /ros_ws/install/setup.bash ]; then
  # shellcheck disable=SC1091
  source /ros_ws/install/setup.bash
fi
set -u

if [[ -d /run/uberos-versions ]]; then
  ros_base_version="$(timeout 5 dpkg-query -W -f='${Version}' "ros-${ROS_DISTRO}-ros-base")" || {
    echo "WARNING: unable to determine the ROS base package version" >&2
    ros_base_version=''
  }
  if version_tmp="$(mktemp /run/uberos-versions/.ros.XXXXXXXX)"; then
    if ! { printf '%s\n' "${HOSTNAME:-}" "${ROS_DISTRO}" "${ros_base_version}" > "${version_tmp}" &&
      mv -f "${version_tmp}" /run/uberos-versions/ros.info; }; then
      echo "WARNING: unable to publish ROS version information" >&2
      rm -f "${version_tmp}"
    fi
  else
    echo "WARNING: unable to create ROS version report" >&2
  fi
else
  echo "WARNING: ROS version report volume is unavailable" >&2
fi

# ttyd serves a writable bash PTY per WebSocket connection on :7681.
# Each terminal runs inside a named tmux session (via uberos-term) so a
# reconnect — popping the panel into its own window, docking it elsewhere, or
# reloading the page — reattaches the same shell with full scrollback instead
# of spawning a fresh PTY. --url-arg forwards the panel's ?arg=<id> to the
# launcher as the session id; independent ids stay independent shells (F-05).
ttyd --port 7681 --writable --url-arg --cwd /ros_ws /usr/local/bin/uberos-term &
TTYD_PID=$!

# rosbridge exposes the ROS graph over WebSocket on :9090.
ros2 launch rosbridge_server rosbridge_websocket_launch.xml port:=9090 &
ROSBRIDGE_PID=$!

cleanup() {
  kill -TERM "${TTYD_PID}" "${ROSBRIDGE_PID}" 2>/dev/null || true
  wait "${TTYD_PID}" "${ROSBRIDGE_PID}" 2>/dev/null || true
}
trap cleanup TERM INT EXIT

set +e
wait -n "${TTYD_PID}" "${ROSBRIDGE_PID}"
status=$?
set -e
exit "${status}"
