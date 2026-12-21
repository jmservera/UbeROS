#!/usr/bin/env python3
"""Synthetic-data test for eval_slam.py: verify recovery of a known SE2 transform + noise.
eval_slam.py 합성 데이터 테스트: 알려진 SE2 변환 + 노이즈를 복원하는지 확인한다.

Runs without ROS:  python3 tests/test_eval_slam.py
ROS 없이 실행 가능:  python3 tests/test_eval_slam.py
"""
import math
import pathlib
import subprocess
import sys
import tempfile

import numpy as np

from uberos_slam_tools import eval_slam  # noqa: E402

EVAL = pathlib.Path(eval_slam.__file__)


def write_tum(path, t, x, y, yaw):
    with open(path, 'w', encoding='utf-8') as f:
        for ti, xi, yi, ai in zip(t, x, y, yaw):
            f.write(f"{ti:.6f} {xi:.6f} {yi:.6f} 0 0 0 {math.sin(ai / 2):.6f} {math.cos(ai / 2):.6f}\n")


def main():
    rng = np.random.default_rng(0)
    n = 400
    t = np.arange(n) * 0.1
    x = 2.0 * np.cos(0.05 * t)
    y = 2.0 * np.sin(0.05 * t)
    yaw = 0.05 * t + math.pi / 2.0

    # est = R(30deg) * ref + (5, -3) + noise (same trajectory in a different frame).
    # est = R(30deg) * ref + (5, -3) + noise  (다른 프레임에서 본 동일 궤적)
    theta = math.radians(30.0)
    c, s = math.cos(theta), math.sin(theta)
    est_x = c * x - s * y + 5.0 + rng.normal(0.0, 0.02, n)
    est_y = s * x + c * y - 3.0 + rng.normal(0.0, 0.02, n)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = pathlib.Path(tmp)
        write_tum(tmp / 'ref.tum', t, x, y, yaw)
        write_tum(tmp / 'est.tum', t, est_x, est_y, yaw + theta)
        result = subprocess.run(
            [sys.executable, str(EVAL),
             '--est', str(tmp / 'est.tum'), '--ref', str(tmp / 'ref.tum'), '--out', str(tmp)],
            capture_output=True, text=True)
        print(result.stdout)
        if result.returncode != 0:
            print(result.stderr)
            raise SystemExit(f'eval_slam.py failed (exit {result.returncode}) / '
                             f'eval_slam.py 실패 (exit {result.returncode})')

    values = {}
    for line in result.stdout.splitlines():
        key, _, value = line.partition(':')
        try:
            values[key.strip()] = float(value)
        except ValueError:
            pass

    checks = {
        'ATE < 0.05 m': values['ate_rmse_m'] < 0.05,
        'Alignment -30deg / 정렬 -30deg': abs(values['align_theta_deg'] + 30.0) < 1.0,
        'RPE < 0.05 m': values['rpe_trans_rmse_m'] < 0.05,
        '400 matches / 매칭 400': values['matched_poses'] == n,
    }
    for name, ok in checks.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    if not all(checks.values()):
        raise SystemExit('EVAL_TEST_FAILED')
    print('EVAL_TEST_OK')


if __name__ == '__main__':
    main()
