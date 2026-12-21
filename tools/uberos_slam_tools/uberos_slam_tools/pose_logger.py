#!/usr/bin/env python3
"""Record SLAM estimate and reference (odometry) trajectories in TUM format.
SLAM 추정 궤적과 참조(오도메트리) 궤적을 TUM 형식으로 기록한다.

  map -> base_footprint  (slam_toolbox estimate)    -> est.tum
  odom -> base_footprint (Gazebo DiffDrive reference) -> ref.tum
  map -> base_footprint  (slam_toolbox 추정)        -> est.tum
  odom -> base_footprint (Gazebo DiffDrive 참조)    -> ref.tum

TUM format: timestamp tx ty tz qx qy qz qw (one pose per line).
Evaluate afterward with scripts/eval_slam.py or evo.
TUM 형식: timestamp tx ty tz qx qy qz qw (한 줄에 하나)
이후 scripts/eval_slam.py 또는 evo 로 평가한다.
"""
import os

import rclpy
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.time import Time
from tf2_ros import Buffer, TransformListener
from .tum import format_line, stamp_seconds


class PoseLogger(Node):
    def __init__(self):
        super().__init__('pose_logger')
        self.declare_parameter('output_dir', 'results/latest')
        self.declare_parameter('child_frame', 'base_footprint')
        self.declare_parameter('est_parent', 'map')
        self.declare_parameter('ref_parent', 'odom')
        self.output_dir = self.get_parameter('output_dir').value
        self.child = self.get_parameter('child_frame').value
        self.est_parent = self.get_parameter('est_parent').value
        self.ref_parent = self.get_parameter('ref_parent').value
        os.makedirs(self.output_dir, exist_ok=True)
        self.est = open(os.path.join(self.output_dir, 'est.tum'), 'w', encoding='utf-8')
        self.ref = open(os.path.join(self.output_dir, 'ref.tum'), 'w', encoding='utf-8')
        self.buffer = Buffer()
        TransformListener(self.buffer, self)
        self.create_timer(0.1, self.on_timer)

    def lookup(self, parent):
        # Time 0 = latest transform; raises if SLAM has not published map yet.
        # time 0 = 최신 변환. SLAM이 아직 map 을 발행하지 않았으면 예외가 난다.
        try:
            return self.buffer.lookup_transform(parent, self.child, Time())
        # TF exception types differ between versions.
        except Exception:  # noqa: BLE001 - TF 예외 종류가 버전마다 다르다
            return None

    def on_timer(self):
        for parent, handle in ((self.est_parent, self.est), (self.ref_parent, self.ref)):
            tr = self.lookup(parent)
            if tr is None:
                continue
            stamp = tr.header.stamp
            t = stamp_seconds(stamp.sec, stamp.nanosec)
            p = tr.transform.translation
            q = tr.transform.rotation
            handle.write(format_line(t, p.x, p.y, p.z, q.x, q.y, q.z, q.w))
            handle.flush()

    def close(self):
        self.est.close()
        self.ref.close()


def main():
    rclpy.init()
    node = PoseLogger()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.close()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
