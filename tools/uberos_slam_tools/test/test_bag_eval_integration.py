#!/usr/bin/env python3
"""bag_eval integration test: create a synthetic MCAP bag to verify the full reevaluation pipeline.
bag_eval 통합 테스트: 합성 MCAP bag 을 만들어 재평가 파이프라인 전체를 검증한다.

Record /tf, /odom, and /map with rosbag2_py, then run bag_eval and check
est/ref TUM, map, and metrics artifacts. Requires a ROS environment:
rosbag2_py 로 /tf, /odom, /map 을 기록한 뒤 bag_eval 을 실행해
est/ref TUM, 지도, metrics 산출물을 확인한다. ROS 환경이 필요하다:

  source /opt/ros/jazzy/setup.bash
  source /ros_ws/install/setup.bash
  python3 test/test_bag_eval_integration.py
"""
import math
import os
import sys
import tempfile

from builtin_interfaces.msg import Time
from geometry_msgs.msg import (
    Quaternion, Transform, TransformStamped, Vector3,
)
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.serialization import serialize_message
from tf2_msgs.msg import TFMessage

import rosbag2_py

from uberos_slam_tools import bag_eval

CHECKS = []


def check(name, ok):
    CHECKS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}")


def stamp(t):
    msg = Time()
    msg.sec = int(t)
    msg.nanosec = int(round((t - int(t)) * 1e9))
    return msg


def yaw_quat(yaw):
    return Quaternion(x=0.0, y=0.0, z=math.sin(yaw / 2), w=math.cos(yaw / 2))


def tf_message(t, transforms):
    msg = TFMessage()
    for parent, child, x, y, yaw in transforms:
        tr = TransformStamped()
        tr.header.stamp = stamp(t)
        tr.header.frame_id = parent
        tr.child_frame_id = child
        tr.transform = Transform()
        tr.transform.translation = Vector3(x=x, y=y, z=0.0)
        tr.transform.rotation = yaw_quat(yaw)
        msg.transforms.append(tr)
    return msg


def odom_message(t, x, y, yaw):
    msg = Odometry()
    msg.header.stamp = stamp(t)
    msg.header.frame_id = 'odom'
    msg.child_frame_id = 'base_footprint'
    msg.pose.pose.position.x = x
    msg.pose.pose.position.y = y
    msg.pose.pose.orientation = yaw_quat(yaw)
    return msg


def map_message():
    msg = OccupancyGrid()
    msg.header.frame_id = 'map'
    msg.info.resolution = 0.1
    msg.info.width = 4
    msg.info.height = 4
    msg.info.origin.position.x = -0.2
    msg.info.origin.position.y = -0.2
    msg.data = [0, 0, 0, 0,
                0, 100, 100, 0,
                0, 100, 100, 0,
                0, 0, 0, 0]
    return msg


def write_bag(path, steps=50, dt=0.1):
    """Create a five-second synthetic bag following a circular trajectory (10 Hz).
    원형 궤적을 도는 5초짜리 합성 bag (10Hz).
    """
    writer = rosbag2_py.SequentialWriter()
    writer.open(
        rosbag2_py.StorageOptions(uri=path, storage_id='mcap'),
        rosbag2_py.ConverterOptions(
            input_serialization_format='cdr',
            output_serialization_format='cdr'))
    for index, (name, type_name) in enumerate((
            ('/tf', 'tf2_msgs/msg/TFMessage'),
            ('/odom', 'nav_msgs/msg/Odometry'),
            ('/map', 'nav_msgs/msg/OccupancyGrid'))):
        writer.create_topic(rosbag2_py.TopicMetadata(index, name, type_name, 'cdr'))

    writer.write('/map', serialize_message(map_message()), 1)
    for i in range(steps):
        t = i * dt
        x = math.cos(0.2 * t)
        y = math.sin(0.2 * t)
        yaw = 0.2 * t + math.pi / 2
        ns = int(t * 1e9) + 2
        writer.write('/tf', serialize_message(tf_message(
            t, [('map', 'odom', 0.0, 0.0, 0.0),
                ('odom', 'base_footprint', x, y, yaw)])), ns)
        writer.write('/odom', serialize_message(odom_message(t, x, y, yaw)), ns + 1)
    return steps


def read_tum(path):
    with open(path, encoding='utf-8') as handle:
        return [line.split() for line in handle if line.strip()]


def main():
    steps = 50
    with tempfile.TemporaryDirectory() as tmp:
        bag = os.path.join(tmp, 'bag')
        out = os.path.join(tmp, 'out')
        write_bag(bag, steps=steps)

        argv = sys.argv
        sys.argv = ['bag_eval', '--bag', bag, '--out', out]
        try:
            rc = bag_eval.main()
        finally:
            sys.argv = argv

        check('bag_eval exit 0', rc == 0)
        est = read_tum(os.path.join(out, 'est.tum'))
        ref = read_tum(os.path.join(out, 'ref.tum'))
        check(f'est.tum {steps} poses / est.tum {steps} 포즈', len(est) == steps)
        check(f'ref.tum {steps} poses / ref.tum {steps} 포즈', len(ref) == steps)
        check('First est pose = odom->base (1, 0) / 첫 est 포즈 = odom->base (1, 0)',
              abs(float(est[0][1]) - 1.0) < 1e-6 and abs(float(est[0][2])) < 1e-6)
        check('est and ref trajectories match / est 와 ref 궤적 일치',
              all(abs(float(a[1]) - float(b[1])) < 1e-5
                  and abs(float(a[2]) - float(b[2])) < 1e-5
                  for a, b in zip(est, ref)))

        with open(os.path.join(out, 'map.pgm'), 'rb') as handle:
            raw = handle.read()
        check('map.pgm header / map.pgm 헤더', raw.startswith(b'P5\n4 4\n255\n'))
        check('map.pgm has 4 occupied pixels / map.pgm 점유 픽셀 4개', raw[13:].count(0) == 4)

        metrics_path = os.path.join(out, 'metrics.md')
        check('metrics.md created / metrics.md 생성', os.path.exists(metrics_path))
        if os.path.exists(metrics_path):
            with open(metrics_path, encoding='utf-8') as handle:
                text = handle.read()
            ate = float(text.split('| ate_rmse_m |')[1].split('|')[0])
            check('ATE ≈ 0 (identical trajectories) / ATE ≈ 0 (동일 궤적)', ate < 1e-4)

    print()
    if all(CHECKS):
        print('BAG_EVAL_INTEGRATION_TEST_OK')
        return 0
    print(f'BAG_EVAL_INTEGRATION_TEST_FAILED ({CHECKS.count(False)})')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
