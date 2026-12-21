# uberos_slam_tools

[English](README.en.md) | [한국어](README.md)

SLAM trajectory recording and evaluation tools for the UbeROS workspace.
Ported from `scripts/` and `tests/` in `remrob-slam-lab` (MIT; see NOTICE below).

> **Language options:** the native SLAM Lab panel and standalone `/experiment/`
> web page offer English/Korean selectors. The initial language follows your
> browser locale; an explicit choice is saved when browser storage is available.
> CLI/API diagnostics include both English and Korean.

## Where to run each module

| Module | Execution environment | Dependencies |
|---|---|---|
| `tum` | Anywhere | None |
| `eval_slam` | Anywhere | numpy |
| `pose_logger` | ROS 2 container (`uberos-ros-1`) | rclpy, tf2_ros |
| `gt_logger` | Gazebo container with the `gz` CLI | gz CLI |
| `scan_logic` | Anywhere | None |
| `wander` | ROS 2 container | rclpy, sensor_msgs |
| `bag_eval` | ROS 2 container | rosbag2_py, rclpy, nav_msgs, tf2_msgs, numpy |

`gt_logger` parses Gazebo's `gz topic -e` text stream, so it must run inside the
Gazebo service container where `gz` is installed. The ROS container does not have `gz`.

## Build and test (ROS container)

```bash
source /opt/ros/jazzy/setup.bash
cd /ros_ws && colcon build --symlink-install --packages-select uberos_slam_tools
source /ros_ws/install/setup.bash

python3 src/uberos_slam_tools/test/test_eval_slam.py
python3 src/uberos_slam_tools/test/test_eval_slam_edge.py
python3 src/uberos_slam_tools/test/test_tum.py
python3 src/uberos_slam_tools/test/test_scan_logic.py
python3 src/uberos_slam_tools/test/test_gt_logger.py
python3 src/uberos_slam_tools/test/test_bag_eval.py
python3 src/uberos_slam_tools/test/test_bag_eval_integration.py
# experiment API error paths (server.py is mounted at /experiment)
python3 /experiment/test_server.py
# Only in an environment with evo installed:
python3 src/uberos_slam_tools/test/test_eval_slam_evo.py
```

## Usage example

```bash
ros2 run uberos_slam_tools eval_slam \
  --est results/run/est.tum --ref results/run/gt.tum --out results/run \
  --ref-label "Gazebo ground truth (model pose)"
```

Why use `ros2 run`? ament_python executables are installed in `lib/<pkg>/`,
which is not automatically added to PATH (the Jazzy default). Running the
executable by path is also possible:
`/ros_ws/install/uberos_slam_tools/lib/uberos_slam_tools/eval_slam`.

## SLAM experiment (TB3 + Gazebo Harmonic, inside the container)

`scripts/slam_experiment.sh` launches its own Gazebo (Harmonic) inside the ROS
container, runs a TB3 + Nav2 + slam_toolbox experiment, and saves the
bag/map/TUM/metrics. It is separate from the `gazebo` service (Ionic). The
experiment shell uses `ROS_DOMAIN_ID=77` (default multicast discovery), isolated
from the UbeROS stack (domain 42 + discovery server).

```bash
source /opt/ros/jazzy/setup.bash && source /ros_ws/install/setup.bash
cd /ros_ws/src/uberos_slam_tools
OUT=/ros_ws/results/run1 bash scripts/slam_experiment.sh 45   # 45-second experiment
```

Outputs: `bag/` (MCAP), `map.pgm/yaml`, `est.tum`, `ref.tum`, `gt.tum`,
`metrics.md/csv`, `sim.log`, `bag.log`, `logger.log`, `gt.log`, `wander.log`.
The reference trajectory is SceneBroadcaster ground truth from
`worlds/tb3_sandbox_gt.sdf.xacro`, falling back to odometry if unavailable.
Measured example: ATE RMSE ≈ 0.02m, RPE ≈ 0.02m/1~3° (45 seconds).

## Offline reevaluation (bag → map/trajectories/metrics)

Regenerate maps, trajectories, and metrics from an MCAP bag alone, without a
simulator. `/map` → `map.pgm/yaml`, `/odom` → `ref.tum`,
`/tf` (compose map→base_footprint) → `est.tum`.

```bash
ros2 run uberos_slam_tools bag_eval \
  --bag /ros_ws/results/stage3-run2/bag \
  --out /ros_ws/results/stage3-run2/offline \
  --gt  /ros_ws/results/stage3-run2/gt.tum        # If omitted, evaluate against ref (odom)
```

Use `--delta` and `--max-dt` to change evaluation parameters and repeatedly
compare the same bag.
Validation example (stage3-run2): offline est.tum has ATE 0.0069m relative to
runtime est.tum; offline map.pgm has the same dimensions as the saved map and
4.8% different pixels; GT-based ATE is 0.0232m (consistent with the original
metrics value of 0.0256m).
