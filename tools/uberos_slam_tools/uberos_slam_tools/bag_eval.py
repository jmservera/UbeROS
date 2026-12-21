#!/usr/bin/env python3
"""Offline MCAP bag evaluation: regenerate maps, trajectories, and metrics without a simulator.
MCAP bag 오프라인 재평가: 시뮬레이터 없이 지도/궤적/metrics 를 재생성한다.

Use only topics recorded in the bag:
  /map   (nav_msgs/OccupancyGrid) → map.pgm + map.yaml (last map)
  /odom  (nav_msgs/Odometry)      → ref.tum
  /tf, /tf_static (tf2_msgs/TFMessage) → compose map -> base_footprint → est.tum
bag 에 기록된 토픽만 사용한다:
  /map   (nav_msgs/OccupancyGrid) → map.pgm + map.yaml (마지막 지도)
  /odom  (nav_msgs/Odometry)      → ref.tum
  /tf, /tf_static (tf2_msgs/TFMessage) → map -> base_footprint 합성 → est.tum

Then compute ATE/RPE with eval_slam (against GT with --gt, otherwise against ref).
Repeat comparisons using the same bag with different evaluation parameters (--delta, --max-dt).
이후 eval_slam 으로 ATE/RPE 를 계산한다 (--gt 가 있으면 GT 기준, 없으면 ref 기준).
같은 bag 으로 평가 파라미터(--delta, --max-dt)를 바꿔 반복 비교할 수 있다.

Usage:
사용:
  ros2 run uberos_slam_tools bag_eval --bag /ros_ws/results/run1/bag \
      --out /ros_ws/results/run1/offline --gt /ros_ws/results/run1/gt.tum
"""
import argparse
import math
import os
import subprocess
import sys
from collections import deque

import numpy as np
import rosbag2_py
from nav_msgs.msg import OccupancyGrid, Odometry
from rclpy.serialization import deserialize_message
from tf2_msgs.msg import TFMessage

from . import eval_slam as eval_slam_module

EST_PARENT = 'map'
EST_CHILD = 'base_footprint'


def open_reader(path):
    reader = rosbag2_py.SequentialReader()
    reader.open(
        rosbag2_py.StorageOptions(uri=path, storage_id='mcap'),
        rosbag2_py.ConverterOptions(
            input_serialization_format='cdr',
            output_serialization_format='cdr'))
    topics = {t.name: t.type for t in reader.get_all_topics_and_types()}
    return reader, topics


# --- 3D transforms (numpy only) ----------------------------------------------
# --- 3D 변환 (numpy 만 사용) -------------------------------------------------
class Transform:
    def __init__(self, p, q):
        self.p = np.asarray(p, dtype=float)
        self.q = tuple(float(v) for v in q)  # (x, y, z, w)

    @classmethod
    def identity(cls):
        return cls((0.0, 0.0, 0.0), (0.0, 0.0, 0.0, 1.0))

    def inverse(self):
        qi = (-self.q[0], -self.q[1], -self.q[2], self.q[3])
        return Transform(-rotate(qi, self.p), qi)

    def compose(self, other):
        return Transform(self.p + rotate(self.q, other.p), quat_mul(self.q, other.q))


def quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return (aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz)


def rotate(q, v):
    x, y, z, w = q
    vx, vy, vz = v
    tx = 2.0 * (y * vz - z * vy)
    ty = 2.0 * (z * vx - x * vz)
    tz = 2.0 * (x * vy - y * vx)
    return np.array([vx + w * tx + (y * tz - z * ty),
                     vy + w * ty + (z * tx - x * tz),
                     vz + w * tz + (x * ty - y * tx)])


def lookup(edges, target, source):
    """Find the source pose in the target frame by BFS over the latest edge graph.
    target 프레임 기준 source 포즈를 최신 엣지 그래프에서 BFS 로 찾는다.
    """
    queue = deque([(target, Transform.identity())])
    seen = {target}
    while queue:
        frame, t_target_frame = queue.popleft()
        if frame == source:
            return t_target_frame
        for nxt, t_frame_next in edges.get(frame, ()):
            if nxt in seen:
                continue
            seen.add(nxt)
            queue.append((nxt, t_target_frame.compose(t_frame_next)))
    return None


def add_edge(edges, parent, child, transform):
    edges.setdefault(parent, []).append((child, transform))
    edges.setdefault(child, []).append((parent, transform.inverse()))


def latest_edges(latest, static):
    edges = {}
    for (parent, child), transform in {**static, **latest}.items():
        add_edge(edges, parent, child, transform)
    return edges


# --- Write artifacts --------------------------------------------------------
# --- 산출물 기록 -------------------------------------------------------------
def write_map(msg, out_dir):
    width, height = msg.info.width, msg.info.height
    data = np.asarray(msg.data, dtype=np.int8).reshape((height, width))
    # OccupancyGrid: -1 unknown, 0 free, 100 occupied. PGM: 205 / 254 / 0.
    image = np.full((height, width), 205, dtype=np.uint8)
    image[data == 0] = 254
    image[data >= 100] = 0
    # The ROS origin is bottom-left; image rows run top to bottom.
    image = np.flipud(image)  # ROS 원점은 좌하단, 이미지 행은 위→아래
    path = os.path.join(out_dir, 'map.pgm')
    with open(path, 'wb') as handle:
        handle.write(b'P5\n%d %d\n255\n' % (width, height))
        handle.write(image.tobytes())
    origin = msg.info.origin
    orientation = origin.orientation
    yaw = math.atan2(
        2.0 * (orientation.w * orientation.z + orientation.x * orientation.y),
        1.0 - 2.0 * (orientation.y * orientation.y + orientation.z * orientation.z))
    with open(os.path.join(out_dir, 'map.yaml'), 'w', encoding='utf-8') as handle:
        handle.write('image: map.pgm\n')
        handle.write(f'resolution: {msg.info.resolution}\n')
        handle.write(f'origin: [{origin.position.x}, {origin.position.y}, {yaw}]\n')
        handle.write('negate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.196\n')
    return path


def write_pose(handle, stamp, pose):
    t = stamp.sec + stamp.nanosec * 1e-9
    p, q = pose.position, pose.orientation
    handle.write(f'{t:.6f} {p.x:.6f} {p.y:.6f} {p.z:.6f} '
                 f'{q.x:.6f} {q.y:.6f} {q.z:.6f} {q.w:.6f}\n')


def run_bag(bag, out_dir):
    reader, topics = open_reader(bag)
    latest, static = {}, {}
    map_msg = None
    est_count = 0
    last_emit = None
    est_path = os.path.join(out_dir, 'est.tum')
    ref_path = os.path.join(out_dir, 'ref.tum')
    with open(est_path, 'w', encoding='utf-8') as est, \
            open(ref_path, 'w', encoding='utf-8') as ref:
        while reader.has_next():
            topic, data, _ = reader.read_next()
            msg_type = topics.get(topic, '')
            if topic == '/map' and msg_type.endswith('OccupancyGrid'):
                map_msg = deserialize_message(data, OccupancyGrid)
            elif topic == '/odom' and msg_type.endswith('Odometry'):
                odom = deserialize_message(data, Odometry)
                write_pose(ref, odom.header.stamp, odom.pose.pose)
            elif topic in ('/tf', '/tf_static') and msg_type.endswith('TFMessage'):
                msg = deserialize_message(data, TFMessage)
                target = static if topic == '/tf_static' else latest
                for tr in msg.transforms:
                    t = tr.transform.translation
                    q = tr.transform.rotation
                    target[(tr.header.frame_id, tr.child_frame_id)] = Transform(
                        (t.x, t.y, t.z), (q.x, q.y, q.z, q.w))
                if topic == '/tf':
                    # Sample at 10 Hz using base_footprint update timestamps.
                    # base_footprint 갱신 시각 기준으로 10Hz 샘플링한다.
                    stamp = None
                    for tr in msg.transforms:
                        if tr.child_frame_id == EST_CHILD:
                            stamp = tr.header.stamp
                    if stamp is not None:
                        now = stamp.sec + stamp.nanosec * 1e-9
                        if last_emit is None or now - last_emit >= 0.099:
                            pose = lookup(latest_edges(latest, static), EST_PARENT, EST_CHILD)
                            if pose is not None:
                                last_emit = now
                                est.write(f'{now:.6f} {pose.p[0]:.6f} {pose.p[1]:.6f} '
                                          f'{pose.p[2]:.6f} {pose.q[0]:.6f} {pose.q[1]:.6f} '
                                          f'{pose.q[2]:.6f} {pose.q[3]:.6f}\n')
                                est_count += 1
    map_path = write_map(map_msg, out_dir) if map_msg is not None else None
    return est_path, ref_path, map_path, est_count


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--bag', required=True, help='MCAP bag directory / MCAP bag 디렉터리')
    parser.add_argument('--out', default=None,
                        help='Output directory (default: <bag>/../offline_eval) / '
                             '출력 디렉터리 (기본: <bag>/../offline_eval)')
    parser.add_argument('--gt', default=None,
                        help='GT TUM (use as reference if provided) / GT TUM (있으면 이를 참조로 평가)')
    parser.add_argument('--ref-label', default=None)
    parser.add_argument('--delta', type=float, default=1.0, help='RPE interval [s] / RPE 간격 [s]')
    parser.add_argument('--max-dt', type=float, default=0.05,
                        help='Maximum association time difference [s] / 연관 최대 시간차 [s]')
    args = parser.parse_args()

    out_dir = args.out or os.path.join(os.path.dirname(os.path.abspath(args.bag)), 'offline_eval')
    os.makedirs(out_dir, exist_ok=True)

    est_path, ref_path, map_path, est_count = run_bag(args.bag, out_dir)
    print(f'map: {map_path or "(none) / (없음)"}')
    print(f'est.tum: {est_count} poses  ref.tum: {ref_path}')

    if est_count == 0:
        raise SystemExit('ERROR: Could not reconstruct map->base_footprint from the bag (check /tf) / '
                         'ERROR: map->base_footprint 를 bag 에서 복원하지 못했습니다 (/tf 확인)')

    ref = args.gt or ref_path
    label = args.ref_label or ('GT' if args.gt else 'Gazebo DiffDrive odometry (bag)')
    return subprocess.call([
        sys.executable, eval_slam_module.__file__,
        '--est', est_path, '--ref', ref, '--out', out_dir,
        '--ref-label', label, '--delta', str(args.delta), '--max-dt', str(args.max_dt)])


if __name__ == '__main__':
    sys.exit(main())
