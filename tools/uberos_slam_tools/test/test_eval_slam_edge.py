#!/usr/bin/env python3
"""Edge-case tests for eval_slam.py.
eval_slam.py 엣지 케이스 테스트.

tests/test_eval_slam.py covers the normal path (alignment/ATE/RPE recovery).
Here, verify abnormal input (empty files, bad format, no associations, NaN,
reversed timestamps, no RPE interval) and nearest RPE-pair selection.
정상 경로(정렬/ATE/RPE 복원)는 tests/test_eval_slam.py 가 담당하고, 여기서는
비정상 입력(빈 파일·형식 오류·비연관·NaN·시간 역순·RPE 구간 없음)과
RPE 최근접 쌍 선택 로직을 검증한다.

Runs without ROS:  python3 tests/test_eval_slam_edge.py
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
    help_result = subprocess.run(
        [sys.executable, str(EVAL), '--help'], capture_output=True, text=True)
    help_text = ' '.join(help_result.stdout.split())
    check("CLI help includes English and Korean",
          help_result.returncode == 0
          and 'Compute ATE/RPE' in help_text
          and 'TUM 궤적(est/ref)을 비교해 ATE/RPE 를 계산한다.' in help_text
          and 'Reference TUM file / 참조 TUM 파일' in help_text)

    # --- Unit: nearest RPE-pair selection -----------------------------------
    # --- 단위: RPE 최근접 쌍 선택 -------------------------------------------
    t = np.array([0.0, 0.4, 1.0, 2.0])
    check("match_delta: closest to delta, not the first point past it / "
          "match_delta: 처음 넘는 지점 대신 delta 에 가장 가까운 쌍",
          eval_slam.match_delta(t, 0, 1.0, 0.1) == 2)
    check("match_delta: None outside tolerance / match_delta: 허용 오차 밖이면 None",
          eval_slam.match_delta(np.array([0.0, 0.2]), 0, 1.0, 0.1) is None)
    check("match_delta: do not select self / match_delta: 자기 자신은 선택하지 않음",
          eval_slam.match_delta(np.array([0.0]), 0, 1.0, 0.1) is None)

    # --- Unit: association (associate) --------------------------------------
    # --- 단위: 연관(associate) ----------------------------------------------
    idx = eval_slam.associate(np.array([0.0, 1.0, 2.0]),
                              np.array([0.02, 0.98, 2.2]), 0.05)
    check("associate: nearest + -1 outside max_dt / associate: 최근접 + max_dt 밖은 -1",
          list(idx) == [0, 1, -1])

    n = 50
    tt = np.arange(n) * 0.1
    xx = 2.0 * np.cos(0.05 * tt)
    yy = 2.0 * np.sin(0.05 * tt)
    yaw = 0.05 * tt + math.pi / 2.0

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = pathlib.Path(tmpdir)
        write_tum(tmp / 'est.tum', tt, xx, yy, yaw)
        write_tum(tmp / 'ref.tum', tt, xx, yy, yaw)

        # 1) Empty est file.
        # 1) 빈 est 파일
        (tmp / 'est.tum').write_text('', encoding='utf-8')
        r = run_cli(tmp)
        check("Empty est: failure + ERROR message / 빈 est: 실패 + ERROR 메시지",
              r.returncode != 0 and 'ERROR' in r.stderr)
        check("Empty trajectory error includes English before Korean",
              'Empty trajectory' in r.stderr and '궤적이 비어 있음' in r.stderr
              and r.stderr.index('Empty trajectory') < r.stderr.index('궤적이 비어 있음'))

        # 2) Incorrect column count.
        # 2) 잘못된 열 수
        (tmp / 'est.tum').write_text('0 0 0 0\n', encoding='utf-8')
        r = run_cli(tmp)
        check("4-column input: failure + 8-column guidance / 4열 입력: 실패 + 8열 안내",
              r.returncode != 0 and '8열' in r.stderr)
        check("Column-count error includes English and Korean",
              'TUM requires 8 columns' in r.stderr and 'TUM 형식은 8열' in r.stderr)

        # 3) No timestamp overlap.
        # 3) 시간이 전혀 겹치지 않음
        write_tum(tmp / 'est.tum', tt + 1000.0, xx, yy, yaw)
        r = run_cli(tmp)
        check("Unassociated trajectories: failure + too-few-associations guidance / "
              "비연관 궤적: 실패 + 연관 부족 안내",
              r.returncode != 0 and '연관된 포즈가 너무 적음' in r.stderr)

        # 4) Warn about NaN poses, exclude them, and evaluate the rest.
        # 4) NaN 포즈는 경고 후 제외하고 나머지로 평가
        est_x = xx.copy()
        est_x[3] = float('nan')
        write_tum(tmp / 'est.tum', tt, est_x, yy, yaw)
        r = run_cli(tmp)
        check("NaN poses: warning then success / NaN 포즈: 경고 후 성공",
              r.returncode == 0 and 'WARN' in r.stderr)
        if r.returncode == 0:
            check("NaN poses: matched = n - 1 / NaN 포즈: matched = n - 1",
                  int(read_metrics(tmp)['matched_poses']) == n - 1)

        # 5) Sort reversed timestamps before normal evaluation.
        # 5) 시간 역순 입력도 정렬 후 정상 평가
        write_tum(tmp / 'est.tum', tt[::-1], xx[::-1], yy[::-1], yaw[::-1])
        r = run_cli(tmp)
        check("Reversed est timestamps: normal evaluation / 시간 역순 est: 정상 평가",
              r.returncode == 0 and int(read_metrics(tmp)['matched_poses']) == n)

        # 6) delta exceeds trajectory length → no RPE pairs, nan + warning.
        # 6) delta 가 궤적 길이보다 큼 → RPE 쌍 없음, nan + 경고
        write_tum(tmp / 'est.tum', tt, xx, yy, yaw)
        r = run_cli(tmp, '--delta', '100')
        values = read_metrics(tmp) if r.returncode == 0 else {}
        check("No RPE interval: success + rpe_pairs=0 + nan warning / "
              "RPE 구간 없음: 성공 + rpe_pairs=0 + nan 경고",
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
