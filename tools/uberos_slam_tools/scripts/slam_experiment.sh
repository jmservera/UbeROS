#!/usr/bin/env bash
# =============================================================================
# UbeROS SLAM experiment: TB3 (Gazebo Harmonic, inside the ROS container) + slam_toolbox
# UbeROS SLAM 실험: TB3(Gazebo Harmonic, ROS 컨테이너 내부) + slam_toolbox
#
#   Usage: ./scripts/slam_experiment.sh [DURATION in seconds]
#   사용: ./scripts/slam_experiment.sh [DURATION초]
#         OUT=/ros_ws/results/run1 ./scripts/slam_experiment.sh 45
#
#   Artifacts in $OUT:
#   산출물 $OUT:
#     bag/ (MCAP)  map.pgm/map.yaml  est.tum  ref.tum  gt.tum
#     metrics.md  metrics.csv  sim.log  bag.log  logger.log  gt.log  wander.log
#
#   Reference trajectory: ground truth parsed by gt_logger from
#   /world/default/pose/info, published by SceneBroadcaster in
#   worlds/tb3_sandbox_gt.sdf.xacro. Fall back to Gazebo DiffDrive odometry
#   (ref.tum) on failure.
#   Estimated trajectory: slam_toolbox map->base_footprint.
#   참조 궤적: worlds/tb3_sandbox_gt.sdf.xacro 의 SceneBroadcaster 가 발행하는
#   /world/default/pose/info 를 gt_logger 가 파싱한 ground truth. 실패하면
#   Gazebo DiffDrive 오도메트리(ref.tum)로 폴백한다.
#   추정 궤적: slam_toolbox 의 map->base_footprint.
#
#   To isolate from the UbeROS stack (ROS_DOMAIN_ID=42 + Fast DDS discovery server),
#   the experiment shell uses ROS_DOMAIN_ID=77 + default multicast discovery.
#   UbeROS 스택(ROS_DOMAIN_ID=42 + Fast DDS discovery server)과 격리하기 위해
#   실험 셸은 ROS_DOMAIN_ID=77 + 기본 multicast discovery 를 사용한다.
# =============================================================================
set -uo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DURATION="${1:-${DURATION:-45}}"
OUT="${OUT:-/ros_ws/results/$(date +%Y%m%d-%H%M%S)}"
ROBOT_NAME="${ROBOT_NAME:-turtlebot3_waffle}"
WORLD_FILE="${WORLD_FILE:-$PROJECT_DIR/worlds/tb3_sandbox_gt.sdf.xacro}"

# Isolate from the UbeROS stack (disable discovery server + use a separate domain).
# UbeROS 스택과 격리 (discovery server 해제 + 별도 도메인).
unset ROS_DISCOVERY_SERVER FASTDDS_DEFAULT_PROFILES_FILE
export ROS_DOMAIN_ID="${EXPERIMENT_ROS_DOMAIN_ID:-77}"
export TURTLEBOT3_MODEL="${TURTLEBOT3_MODEL:-waffle}"

set +u
# shellcheck source=/dev/null
source "/opt/ros/${ROS_DISTRO:-jazzy}/setup.bash"
if [ -f /ros_ws/install/setup.bash ]; then
    # shellcheck source=/dev/null
    source /ros_ws/install/setup.bash
fi
set -u

if ! command -v ros2 >/dev/null 2>&1; then
    echo "ERROR: ros2 not found. Source the ROS 2 environment. / ERROR: ros2 가 없습니다. ROS 2 환경을 source 하세요."
    exit 1
fi

mkdir -p "$OUT"
echo "== Starting SLAM experiment / SLAM 실험 시작 =="
echo "   OUT=$OUT"
echo "   DURATION=${DURATION}s  ROS_DOMAIN_ID=${ROS_DOMAIN_ID}"

PIDS=()
SIM_PID=""
cleanup() {
    trap - EXIT INT TERM
    local p
    # ros2 run may stop only the wrapper, leaving nodes alive; also clean up by binary path.
    # Non-interactive background jobs may inherit ignored SIGINT, so use TERM
    # (rosbag2/rclcpp/gz all handle TERM).
    # ros2 run 은 래퍼만 종료되고 실제 노드가 살아남을 수 있어 바이너리 경로로 함께 정리한다.
    # 비대화형 background job 으로 기동된 경우 SIGINT 는 상속된 무시 상태일 수 있어
    # TERM 을 쓴다 (rosbag2/rclcpp/gz 모두 TERM 을 처리한다).
    pkill -TERM -f "/ros_ws/install/uberos_slam_tools/lib/uberos_slam_tools/" 2>/dev/null || true
    # Also clean up ros2 run wrapper children (actual node binaries) at their separate path.
    # ros2 run 래퍼의 자식(실제 노드 바이너리)은 별도 경로라 함께 정리한다.
    pkill -TERM -f "/opt/ros/.*/lib/foxglove_bridge/foxglove_bridge" 2>/dev/null || true
    for p in "${PIDS[@]:-}"; do
        [ -n "$p" ] || continue
        kill -TERM "$p" 2>/dev/null || true
    done
    if [ -n "$SIM_PID" ]; then
        kill -TERM -- "-$SIM_PID" 2>/dev/null || true
    fi
    sleep 2
    pkill -9 -f "/ros_ws/install/uberos_slam_tools/lib/uberos_slam_tools/" 2>/dev/null || true
    for p in "${PIDS[@]:-}"; do
        [ -n "$p" ] || continue
        kill -9 "$p" 2>/dev/null || true
    done
    if [ -n "$SIM_PID" ]; then
        kill -9 -- "-$SIM_PID" 2>/dev/null || true
    fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

# 1) Simulator + Nav2 + SLAM (headless, no RViz).
# 1) 시뮬레이터 + Nav2 + SLAM (헤드리스, RViz 없음)
echo "[1/5] Starting simulator (Gazebo headless + Nav2 + slam_toolbox) / [1/5] 시뮬레이터 기동 (Gazebo headless + Nav2 + slam_toolbox)"
setsid ros2 launch nav2_bringup tb3_simulation_launch.py \
    slam:=True use_rviz:=False headless:=True world:="$WORLD_FILE" \
    > "$OUT/sim.log" 2>&1 &
SIM_PID=$!

READY=0
for _ in {1..90}; do
    TOPICS="$(ros2 topic list 2>/dev/null || true)"
    if grep -qx "/scan" <<<"$TOPICS" && grep -qx "/map" <<<"$TOPICS"; then
        READY=1
        break
    fi
    sleep 1
done
if [ "$READY" -ne 1 ]; then
    echo "ERROR: /scan or /map did not appear within 90 seconds. Log: / ERROR: /scan 또는 /map 이 90초 안에 나타나지 않았습니다. 로그:"
    tail -20 "$OUT/sim.log"
    exit 1
fi

# 2) Record trajectories + drive + rosbag (stop the bag cleanly with timeout to write metadata).
# 2) 궤적 기록 + 주행 + rosbag (bag 은 timeout 으로 정상 종료시켜야 metadata 가 기록된다)
echo "[2/5] Start recording (est/ref/gt TUM) + driving + MCAP bag (${DURATION}s) / [2/5] 기록 시작 (est/ref/gt TUM) + 주행 + MCAP bag (${DURATION}s)"
ros2 run uberos_slam_tools pose_logger --ros-args -p output_dir:="$OUT" \
    > "$OUT/logger.log" 2>&1 &
PIDS+=("$!")
ros2 run uberos_slam_tools gt_logger --output "$OUT/gt.tum" --model "$ROBOT_NAME" \
    > "$OUT/gt.log" 2>&1 &
PIDS+=("$!")
ros2 run uberos_slam_tools wander > "$OUT/wander.log" 2>&1 &
WANDER_PID=$!
PIDS+=("$WANDER_PID")

# Foxglove visualization: /foxglove (proxy) → :8765. View /map, /scan, and TF
# from experiment domain 77 in 3D in the browser's Foxglove Studio.
# Foxglove 시각화: /foxglove (proxy) → :8765. 실험 도메인(77)의 /map·/scan·TF 를
# 브라우저의 Foxglove Studio 에서 3D 로 볼 수 있다.
ros2 run foxglove_bridge foxglove_bridge > "$OUT/foxglove.log" 2>&1 &
PIDS+=("$!")

# Keep the bag in the background and wait for duration. Bash handles traps only
# after a foreground child exits, so wrapping with timeout delays stop (SIGINT)
# requests until the bag exits. Waiting on sleep runs traps immediately on a signal.
# bag 은 백그라운드로 두고 duration 만큼 대기한다. bash 는 foreground 자식이
# 끝나야 트랩을 처리하므로, timeout 으로 감싸면 중지(SIGINT) 요청이 bag 종료
# 시점까지 지연된다. sleep 을 wait 하면 시그널 수신 즉시 트랩이 실행된다.
ros2 bag record -s mcap -o "$OUT/bag" \
    /scan /tf /tf_static /odom /map /cmd_vel /clock > "$OUT/bag.log" 2>&1 &
BAG_PID=$!
PIDS+=("$BAG_PID")
sleep "$DURATION" &
SLEEP_PID=$!
wait "$SLEEP_PID" 2>/dev/null || true
# Wait for metadata to flush during normal shutdown.
# 정상 종료 시 metadata flush 를 기다린다.
kill -TERM "$BAG_PID" 2>/dev/null || true
for _ in {1..20}; do
    kill -0 "$BAG_PID" 2>/dev/null || break
    sleep 0.5
done
kill -9 "$BAG_PID" 2>/dev/null || true

# 3) Stop driving + save the map.
# 3) 주행 정지 + 지도 저장
echo "[3/5] Stop driving + save map / [3/5] 주행 정지 + 지도 저장"
kill -TERM "$WANDER_PID" 2>/dev/null || true
pkill -TERM -f "/ros_ws/install/uberos_slam_tools/lib/uberos_slam_tools/wander" 2>/dev/null || true
sleep 1
ros2 topic pub --once /cmd_vel geometry_msgs/msg/Twist "{}" >/dev/null 2>&1 || true
sleep 1
ros2 run nav2_map_server map_saver_cli -f "$OUT/map" --ros-args \
    -p use_sim_time:=true -p save_map_timeout:=10.0 >> "$OUT/sim.log" 2>&1 \
    || echo "  [Warning] Map save failed (can regenerate from /map in the bag) /   [경고] 지도 저장 실패 (bag 의 /map 으로 재생성 가능)"

# 4) Stop recording.
# 4) 기록 종료
echo "[4/5] Stop trajectory recording / [4/5] 궤적 기록 종료"
for p in "${PIDS[@]:-}"; do
    kill -INT "$p" 2>/dev/null || true
done
sleep 2

# 5) Evaluate after shutting down the simulator.
# 5) 시뮬레이터 종료 후 평가
echo "[5/5] Shut down simulator + evaluate / [5/5] 시뮬레이터 종료 + 평가"
kill -INT -- "-$SIM_PID" 2>/dev/null || true
for _ in {1..20}; do
    kill -0 -- "-$SIM_PID" 2>/dev/null || break
    sleep 1
done
if ! kill -0 -- "-$SIM_PID" 2>/dev/null; then
    SIM_PID=""
else
    echo "  [Warning] Simulator process group is still running; cleanup will retry /   [경고] 시뮬레이터 프로세스 그룹이 아직 실행 중이며 정리를 재시도합니다"
fi

if [ -s "$OUT/est.tum" ]; then
    if [ -s "$OUT/gt.tum" ]; then
        REF="$OUT/gt.tum"
        REF_LABEL="Gazebo ground truth (model pose)"
    else
        echo "  [Warning] gt.tum is empty (check gt.log) → falling back to odometry /   [경고] gt.tum 이 비어 있음 (gt.log 확인) → 오도메트리로 폴백"
        REF="$OUT/ref.tum"
        REF_LABEL="Gazebo DiffDrive odometry"
    fi
    ros2 run uberos_slam_tools eval_slam \
        --est "$OUT/est.tum" --ref "$REF" --out "$OUT" --ref-label "$REF_LABEL" \
        || { echo "ERROR: Evaluation failed / ERROR: 평가 실패"; exit 1; }
else
    echo "ERROR: est.tum is empty / ERROR: est.tum 이 비어 있음"
    exit 1
fi
if [ ! -s "$OUT/metrics.md" ]; then
    echo "ERROR: metrics.md was not produced / ERROR: metrics.md 가 생성되지 않았습니다"
    exit 1
fi

echo
echo "== Complete / 완료 =="
[ -f "$OUT/bag/metadata.yaml" ] || echo "  [Warning] Bag metadata missing (abnormal rosbag2 termination) /   [경고] bag metadata 가 없습니다 (rosbag2 비정상 종료)"
[ -f "$OUT/metrics.md" ] || echo "  [Warning] metrics.md missing (evaluation incomplete) /   [경고] metrics.md 가 없습니다 (평가 미완료)"
echo "   Results / 결과: $OUT"
ls -1 "$OUT"
