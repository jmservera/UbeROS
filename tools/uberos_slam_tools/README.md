# uberos_slam_tools

[English](README.en.md) | [한국어](README.md)

UbeROS 워크스페이스용 SLAM 궤적 기록·평가 도구 모음.
`remrob-slam-lab`(MIT)의 `scripts/`·`tests/`에서 이식했다 (아래 NOTICE 참고).

> **Language options:** the native SLAM Lab panel and standalone `/experiment/`
> web page offer English/Korean selectors. The initial language follows your
> browser locale; an explicit choice is saved when browser storage is available.
> CLI/API diagnostics include both English and Korean.

## 모듈별 실행 위치

| 모듈 | 실행 위치 | 의존성 |
|---|---|---|
| `tum` | 어디서나 | 없음 |
| `eval_slam` | 어디서나 | numpy |
| `pose_logger` | ROS 2 컨테이너 (`uberos-ros-1`) | rclpy, tf2_ros |
| `gt_logger` | `gz` CLI가 있는 Gazebo 컨테이너 | gz CLI |
| `scan_logic` | 어디서나 | 없음 |
| `wander` | ROS 2 컨테이너 | rclpy, sensor_msgs |
| `bag_eval` | ROS 2 컨테이너 | rosbag2_py, rclpy, nav_msgs, tf2_msgs, numpy |

`gt_logger`는 Gazebo의 `gz topic -e` 텍스트 스트림을 파싱하므로, `gz`가 설치된
Gazebo 서비스 컨테이너 안에서 실행해야 한다. ROS 컨테이너에는 `gz`가 없다.

## 빌드·테스트 (ROS 컨테이너)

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
# evo가 설치된 환경에서만:
python3 src/uberos_slam_tools/test/test_eval_slam_evo.py
```

## 사용 예

```bash
ros2 run uberos_slam_tools eval_slam \
  --est results/run/est.tum --ref results/run/gt.tum --out results/run \
  --ref-label "Gazebo ground truth (model pose)"
```

`ros2 run`을 쓰는 이유: ament_python 실행 파일은 `lib/<pkg>/`에 설치되고
PATH에 자동 추가되지 않기 때문이다 (Jazzy 기본 동작). 직접 경로 실행도 가능:
`/ros_ws/install/uberos_slam_tools/lib/uberos_slam_tools/eval_slam`.

## SLAM 실험 (TB3 + Gazebo Harmonic, 컨테이너 내부)

`scripts/slam_experiment.sh`는 ROS 컨테이너 안에서 자체 Gazebo(Harmonic)를 띄워
TB3 + Nav2 + slam_toolbox 실험을 수행하고 bag/지도/TUM/metrics를 저장한다.
`gazebo` 서비스(Ionic)와는 분리되어 있고, 실험 셸은 `ROS_DOMAIN_ID=77`
(기본 multicast discovery)로 UbeROS 스택(도메인 42 + discovery server)과 격리된다.

```bash
source /opt/ros/jazzy/setup.bash && source /ros_ws/install/setup.bash
cd /ros_ws/src/uberos_slam_tools
# 45-second experiment
OUT=/ros_ws/results/run1 bash scripts/slam_experiment.sh 45   # 45초 실험
```

산출물: `bag/`(MCAP), `map.pgm/yaml`, `est.tum`, `ref.tum`, `gt.tum`,
`metrics.md/csv`, `sim.log`, `bag.log`, `logger.log`, `gt.log`, `wander.log`.
참조 궤적은 `worlds/tb3_sandbox_gt.sdf.xacro`의 SceneBroadcaster ground truth이며,
없으면 오도메트리로 폴백한다. 실측 예: ATE RMSE ≈ 0.02m, RPE ≈ 0.02m/1~3° (45초).

## 오프라인 재평가 (bag → 지도/궤적/metrics)

시뮬레이터 없이 MCAP bag 만으로 지도·궤적·지표를 재생성한다.
`/map` → `map.pgm/yaml`, `/odom` → `ref.tum`, `/tf`(map→base_footprint 합성) → `est.tum`.

```bash
# If --gt is omitted, evaluate against ref (odom)
ros2 run uberos_slam_tools bag_eval \
  --bag /ros_ws/results/stage3-run2/bag \
  --out /ros_ws/results/stage3-run2/offline \
  --gt  /ros_ws/results/stage3-run2/gt.tum        # 생략하면 ref(odom) 기준 평가
```

`--delta`, `--max-dt` 로 평가 파라미터를 바꿔 같은 bag 을 반복 비교할 수 있다.
검증 예(stage3-run2): 오프라인 est.tum은 런타임 est.tum 대비 ATE 0.0069m,
오프라인 map.pgm은 저장된 지도와 동일 크기·픽셀 4.8% 차이, GT 기준 ATE 0.0232m
(원본 metrics 0.0256m와 일치 범위).
