#!/usr/bin/env python3
"""eval_slam.py 엣지 케이스 테스트.

정상 경로(정렬/ATE/RPE 복원)는 tests/test_eval_slam.py 가 담당하고, 여기서는
비정상 입력(빈 파일·형식 오류·비연관·NaN·시간 역순·RPE 구간 없음)과
RPE 최근접 쌍 선택 로직을 검증한다.

ROS 없이 실행 가능:  python3 tests/test_eval_slam_edge.py
"""
import importlib.util
import math
import pathlib
import subprocess
import sys
import tempfile

import numpy as np

from uberos_slam_tools import eval_slam  # noqa: E402

EVAL = pathlib.Path(eval_slam.__file__)

CHECKS = []


def check(name, ok):
    CHECKS.append(ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name}")


def write_tum(path, t, x, y, yaw):
    with open(path, 'w', encoding='utf-8') as f:
        for ti, xi, yi, ai in zip(t, x, y, yaw):
            f.write(f"{ti:.6f} {xi:.6f} {yi:.6f} 0 0 0 "
                    f"{math.sin(ai / 2):.6f} {math.cos(ai / 2):.6f}\n")


def run_cli(tmp, *extra):
    return subprocess.run(
        [sys.executable, str(EVAL),
         '--est', str(tmp / 'est.tum'), '--ref', str(tmp / 'ref.tum'),
         '--out', str(tmp / 'out'), *extra],
        capture_output=True, text=True)


def read_metrics(tmp):
    values = {}
    for line in (tmp / 'out' / 'metrics.csv').read_text(encoding='utf-8').splitlines()[1:]:
        key, _, value = line.partition(',')
        values[key] = value
    return values


def main():
    # --- 단위: RPE 최근접 쌍 선택 -------------------------------------------
    t = np.array([0.0, 0.4, 1.0, 2.0])
    check("match_delta: 처음 넘는 지점 대신 delta 에 가장 가까운 쌍",
          eval_slam.match_delta(t, 0, 1.0, 0.1) == 2)
    check("match_delta: 허용 오차 밖이면 None",
          eval_slam.match_delta(np.array([0.0, 0.2]), 0, 1.0, 0.1) is None)
    check("match_delta: 자기 자신은 선택하지 않음",
          eval_slam.match_delta(np.array([0.0]), 0, 1.0, 0.1) is None)

    # --- 단위: 연관(associate) ----------------------------------------------
    idx = eval_slam.associate(np.array([0.0, 1.0, 2.0]),
                              np.array([0.02, 0.98, 2.2]), 0.05)
    check("associate: 최근접 + max_dt 밖은 -1", list(idx) == [0, 1, -1])

    n = 50
    tt = np.arange(n) * 0.1
    xx = 2.0 * np.cos(0.05 * tt)
    yy = 2.0 * np.sin(0.05 * tt)
    yaw = 0.05 * tt + math.pi / 2.0

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = pathlib.Path(tmpdir)
        write_tum(tmp / 'est.tum', tt, xx, yy, yaw)
        write_tum(tmp / 'ref.tum', tt, xx, yy, yaw)

        # 1) 빈 est 파일
        (tmp / 'est.tum').write_text('', encoding='utf-8')
        r = run_cli(tmp)
        check("빈 est: 실패 + ERROR 메시지",
              r.returncode != 0 and 'ERROR' in r.stderr)

        # 2) 잘못된 열 수
        (tmp / 'est.tum').write_text('0 0 0 0\n', encoding='utf-8')
        r = run_cli(tmp)
        check("4열 입력: 실패 + 8열 안내",
              r.returncode != 0 and '8열' in r.stderr)

        # 3) 시간이 전혀 겹치지 않음
        write_tum(tmp / 'est.tum', tt + 1000.0, xx, yy, yaw)
        r = run_cli(tmp)
        check("비연관 궤적: 실패 + 연관 부족 안내",
              r.returncode != 0 and '연관된 포즈가 너무 적음' in r.stderr)

        # 4) NaN 포즈는 경고 후 제외하고 나머지로 평가
        est_x = xx.copy()
        est_x[3] = float('nan')
        write_tum(tmp / 'est.tum', tt, est_x, yy, yaw)
        r = run_cli(tmp)
        check("NaN 포즈: 경고 후 성공",
              r.returncode == 0 and 'WARN' in r.stderr)
        if r.returncode == 0:
            check("NaN 포즈: matched = n - 1",
                  int(read_metrics(tmp)['matched_poses']) == n - 1)

        # 5) 시간 역순 입력도 정렬 후 정상 평가
        write_tum(tmp / 'est.tum', tt[::-1], xx[::-1], yy[::-1], yaw[::-1])
        r = run_cli(tmp)
        check("시간 역순 est: 정상 평가",
              r.returncode == 0 and int(read_metrics(tmp)['matched_poses']) == n)

        # 6) delta 가 궤적 길이보다 큼 → RPE 쌍 없음, nan + 경고
        write_tum(tmp / 'est.tum', tt, xx, yy, yaw)
        r = run_cli(tmp, '--delta', '100')
        values = read_metrics(tmp) if r.returncode == 0 else {}
        check("RPE 구간 없음: 성공 + rpe_pairs=0 + nan 경고",
              r.returncode == 0 and values.get('rpe_pairs') == '0'
              and values.get('rpe_trans_rmse_m') == 'nan' and 'WARN' in r.stderr)

    print()
    if all(CHECKS):
        print('EVAL_EDGE_TEST_OK')
        return 0
    print(f'EVAL_EDGE_TEST_FAILED ({CHECKS.count(False)})')
    return 1


if __name__ == '__main__':
    sys.exit(main())
