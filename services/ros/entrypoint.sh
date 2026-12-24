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

# Optional physical robot integration: when UBEROS_DISCOVERY_SERVER_HOST is set,
# use a copy of the active DDS profile with its discovery server address
# replaced by that host. This points to a robot-accessible discovery server
# (on the robot or a shared host). Write under /tmp because /etc/ros may be
# read-only; without this setting, keep the default profile.
# 물리 로봇 연동(선택): UBEROS_DISCOVERY_SERVER_HOST 가 설정되면 active DDS 프로필의
# discovery server 주소를 그 호스트로 바꾼 사본을 사용한다. 로봇이 접근 가능한
# discovery server(로봇 또는 공용 호스트)를 가리키게 하기 위함이다. /etc/ros 는
# 읽기 전용일 수 있어 /tmp 에 쓴다. 미설정 시 기본 프로필을 그대로 쓴다.
if [ -n "${UBEROS_DISCOVERY_SERVER_HOST:-}" ] && [ -f /etc/ros/dds_discovery_active.xml ]; then
  sed "s|<address>discovery-server</address>|<address>${UBEROS_DISCOVERY_SERVER_HOST}</address>|" \
    /etc/ros/dds_discovery_active.xml > /tmp/dds_discovery_active.xml
  export FASTDDS_DEFAULT_PROFILES_FILE=/tmp/dds_discovery_active.xml
fi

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

TTYD_PID=""
EXP_PID=""
ROS_PID=""
shutdown_children() {
  local exit_code=$?
  local pid
  trap - EXIT INT TERM
  for pid in "${ROS_PID}" "${TTYD_PID}" "${EXP_PID}"; do
    [ -n "$pid" ] || continue
    kill -TERM "$pid" 2>/dev/null || true
  done
  for pid in "${ROS_PID}" "${TTYD_PID}" "${EXP_PID}"; do
    [ -n "$pid" ] || continue
    wait "$pid" 2>/dev/null || true
  done
  exit "$exit_code"
}
trap shutdown_children EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

# ttyd serves a writable bash PTY per WebSocket connection on :7681.
# Each terminal runs inside a named tmux session (via uberos-term) so a
# reconnect — popping the panel into its own window, docking it elsewhere, or
# reloading the page — reattaches the same shell with full scrollback instead
# of spawning a fresh PTY. --url-arg forwards the panel's ?arg=<id> to the
# launcher as the session id; independent ids stay independent shells (F-05).
ttyd --port 7681 --writable --url-arg --cwd /ros_ws /usr/local/bin/uberos-term &
TTYD_PID=$!

# Optional SLAM experiment API: start only when services/experiment is mounted.
# SLAM 실험 API (선택): services/experiment 가 마운트된 경우에만 기동한다.
if [ -f /experiment/server.py ]; then
  python3 /experiment/server.py &
  EXP_PID=$!
fi

# rosbridge exposes the ROS graph over WebSocket on :9090.
ros2 launch rosbridge_server rosbridge_websocket_launch.xml port:=9090 &
ROS_PID=$!
wait "$ROS_PID"
