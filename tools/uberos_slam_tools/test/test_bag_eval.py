#!/usr/bin/env python3
"""Test bag_eval's pure logic (no bag file required).
bag_eval 의 순수 로직 테스트 (bag 파일 불필요).

Verify Transform composition/inversion, BFS lookup, and write_map (OccupancyGrid -> PGM/YAML).
Use the README's offline evaluation procedure to check real bag evaluation.
Transform 합성/역변환, BFS lookup, write_map(OccupancyGrid -> PGM/YAML) 을
검증한다. 실제 bag 재평가는 README 의 오프라인 재평가 절차로 확인한다.

Run: python3 test/test_bag_eval.py
실행: python3 test/test_bag_eval.py
"""
import math
import os
import tempfile
from types import SimpleNamespace

import numpy as np

from uberos_slam_tools import bag_eval

CHECKS = []


def check(name, ok):
    CHECKS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}")


def yaw_quat(angle):
    return (0.0, 0.0, math.sin(angle / 2), math.cos(angle / 2))


def close_pose(transform, p, q):
    return (np.allclose(transform.p, p, atol=1e-9)
            and np.allclose(transform.q, q, atol=1e-9))


def main():
    identity = bag_eval.Transform.identity()
    check('identity', close_pose(identity, (0, 0, 0), (0, 0, 0, 1)))

    q90 = yaw_quat(math.pi / 2)
    check('rotate: 90° about z (1,0,0) -> (0,1,0) / rotate: z축 90° 회전 (1,0,0) -> (0,1,0)',
          np.allclose(bag_eval.rotate(q90, (1.0, 0.0, 0.0)), (0.0, 1.0, 0.0), atol=1e-12))

    t1 = bag_eval.Transform((1.0, 0.0, 0.0), q90)
    t2 = bag_eval.Transform((1.0, 0.0, 0.0), identity.q)
    composed = t1.compose(t2)
    check('compose: apply translation + rotation / compose: 평행이동 + 회전 적용',
          close_pose(composed, (1.0, 1.0, 0.0), q90))

    roundtrip = t1.compose(t1.inverse())
    check('inverse: T * T^-1 == identity',
          close_pose(roundtrip, (0, 0, 0), (0, 0, 0, 1)))

    edges = {}
    bag_eval.add_edge(edges, 'map', 'odom', bag_eval.Transform((1.0, 0.0, 0.0), identity.q))
    bag_eval.add_edge(edges, 'odom', 'base', bag_eval.Transform((0.0, 2.0, 0.0), identity.q))
    check('lookup: compose map<-odom<-base / lookup: map<-odom<-base 합성',
          close_pose(bag_eval.lookup(edges, 'map', 'base'), (1.0, 2.0, 0.0), (0, 0, 0, 1)))
    check('lookup: reverse ( base<-map ) / lookup: 역방향( base<-map )',
          close_pose(bag_eval.lookup(edges, 'base', 'map'), (-1.0, -2.0, 0.0), (0, 0, 0, 1)))
    check('lookup: disconnected frame is None / lookup: 연결 없는 프레임은 None',
          bag_eval.lookup(edges, 'map', 'nope') is None)

    q = yaw_quat(math.pi / 2)
    msg = SimpleNamespace(
        info=SimpleNamespace(
            width=2, height=2, resolution=0.05,
            origin=SimpleNamespace(
                position=SimpleNamespace(x=-1.0, y=-2.0),
                orientation=SimpleNamespace(
                    x=q[0], y=q[1], z=q[2], w=q[3]))),
        # ROS origin is bottom-left: row 0 = minimum y. -1 unknown, 0 free, 100 occupied.
        # ROS origin 은 좌하단: 행 0 = y 최소. -1 unknown, 0 free, 100 occupied.
        data=[0, 100, -1, 0],
    )
    with tempfile.TemporaryDirectory() as tmp:
        path = bag_eval.write_map(msg, tmp)
        with open(path, 'rb') as handle:
            raw = handle.read()
        check('write_map: PGM header / write_map: PGM 헤더', raw.startswith(b'P5\n2 2\n255\n'))
        # Image rows run top to bottom, so reverse the original row order.
        # 이미지 행은 위->아래이므로 원본 행 순서가 뒤집힌다.
        check('write_map: pixel values (occupied=0, free=254, unknown=205) / '
              'write_map: 픽셀 값(occupied=0, free=254, unknown=205)',
              list(raw.split(b'\n', 3)[3]) == [205, 254, 254, 0])
        with open(os.path.join(tmp, 'map.yaml'), encoding='utf-8') as handle:
            yaml_text = handle.read()
        origin_line = next(line for line in yaml_text.splitlines() if line.startswith('origin: '))
        origin_values = [float(value) for value in origin_line.removeprefix('origin: [').rstrip(']').split(', ')]
        check('write_map: yaml resolution/origin yaw',
              'resolution: 0.05' in yaml_text
              and origin_values[:2] == [-1.0, -2.0]
              and math.isclose(origin_values[2], math.pi / 2))

    print()
    if all(CHECKS):
        print('BAG_EVAL_TEST_OK')
        return 0
    print(f'BAG_EVAL_TEST_FAILED ({CHECKS.count(False)})')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
