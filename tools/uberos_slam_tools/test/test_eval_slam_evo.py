#!/usr/bin/env python3
"""Cross-check eval_slam.py ↔ evo (SKIP if evo is unavailable).
eval_slam.py ↔ evo 교차검증 (evo 가 없으면 SKIP).

Compare eval_slam.py's ATE/RPE RMSE with evo for the same est/ref TUM files.
eval_slam uses SE2 (planar) Umeyama while evo uses SE3 Umeyama, but for
z=0, yaw-only data these are the same transform and should yield matching values.
같은 est/ref TUM 에 대해 eval_slam.py 의 ATE/RPE RMSE 와 evo 의 값을 비교한다.
eval_slam 은 SE2(평면) Umeyama, evo 는 SE3 Umeyama 를 쓰지만, z=0 · yaw-only
데이터에서는 같은 변환이므로 수치가 일치해야 한다.

  A. With noise: ATE RMSE matches (strict).
  B. Rigid transform only: RPE RMSE ≈ 0 (both).
  A. 노이즈 포함:  ATE RMSE 일치 (엄격)
  B. 강체 변환만:  RPE RMSE ≈ 0 (양쪽 모두)

Run (first command skips without evo; second uses a venv with evo installed):
실행:
  # SKIP if evo is unavailable.
  python3 tests/test_eval_slam_evo.py                 # evo 없으면 SKIP
  # A venv with evo installed.
  /tmp/evo-venv/bin/python tests/test_eval_slam_evo.py  # evo 설치된 venv
"""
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
    CHECKS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}")


def write_tum(path, t, x, y, yaw):
    with open(path, 'w', encoding='utf-8') as f:
        for ti, xi, yi, ai in zip(t, x, y, yaw):
            f.write(f"{ti:.6f} {xi:.6f} {yi:.6f} 0 0 0 "
                    f"{math.sin(ai / 2):.6f} {math.cos(ai / 2):.6f}\n")


def run_eval(tmp):
    r = subprocess.run(
        [sys.executable, str(EVAL),
         '--est', str(tmp / 'est.tum'), '--ref', str(tmp / 'ref.tum'),
         '--out', str(tmp / 'out')],
        capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f'eval_slam.py failed (exit {r.returncode}) / '
                         f'eval_slam.py 실패 (exit {r.returncode}): {r.stderr}')
    values = {}
    for line in (tmp / 'out' / 'metrics.csv').read_text(encoding='utf-8').splitlines()[1:]:
        key, _, value = line.partition(',')
        values[key] = float(value)
    return values


def evo_metrics(ref_path, est_path):
    from evo.core import metrics, sync
    from evo.tools import file_interface
    traj_ref = file_interface.read_tum_trajectory_file(str(ref_path))
    traj_est = file_interface.read_tum_trajectory_file(str(est_path))
    traj_ref, traj_est = sync.associate_trajectories(traj_ref, traj_est, max_diff=0.05)
    traj_est.align(traj_ref)

    ape = metrics.APE(metrics.PoseRelation.translation_part)
    ape.process_data((traj_ref, traj_est))
    ate = ape.get_statistic(metrics.StatisticsType.rmse)

    # 10 Hz → 1 second.
    rpe = metrics.RPE(pose_relation=metrics.PoseRelation.translation_part,
                      delta=10, delta_unit=metrics.Unit.frames)  # 10Hz → 1초
    rpe.process_data((traj_ref, traj_est))
    return ate, rpe.get_statistic(metrics.StatisticsType.rmse)


def main():
    try:
        import evo  # noqa: F401
    except ImportError:
        print('SKIP: evo is not installed (run after pip install evo) / '
              'SKIP: evo 미설치 (pip install evo 후 실행)')
        return 0
    print(f'Comparing with evo {evo.__version__} / evo {evo.__version__} 와 비교')

    rng = np.random.default_rng(0)
    n = 400
    t = np.arange(n) * 0.1
    x = 2.0 * np.cos(0.05 * t)
    y = 2.0 * np.sin(0.05 * t)
    yaw = 0.05 * t + math.pi / 2.0
    theta = math.radians(30.0)
    c, s = math.cos(theta), math.sin(theta)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = pathlib.Path(tmpdir)
        write_tum(tmp / 'ref.tum', t, x, y, yaw)

        # A. Noisy est (same trajectory viewed in a different frame).
        # A. 노이즈 포함 est (다른 프레임에서 본 동일 궤적)
        est_x = c * x - s * y + 5.0 + rng.normal(0.0, 0.02, n)
        est_y = s * x + c * y - 3.0 + rng.normal(0.0, 0.02, n)
        write_tum(tmp / 'est.tum', t, est_x, est_y, yaw + theta)
        ours = run_eval(tmp)
        evo_ate, evo_rpe = evo_metrics(tmp / 'ref.tum', tmp / 'est.tum')
        rel = abs(ours['ate_rmse_m'] - evo_ate)
        print(f"  ATE  ours={ours['ate_rmse_m']:.9f}  evo={evo_ate:.9f}")
        print(f"  RPE  ours={ours['rpe_trans_rmse_m']:.9f}  evo={evo_rpe:.9f}")
        # Compare absolute error because metrics.csv values are rounded to six decimal places.
        # metrics.csv 는 6자리 반올림되어 저장되므로 절대 오차로 비교한다.
        check('A. ATE RMSE matches evo (|Δ| < 1e-6) / A. ATE RMSE evo 와 일치 (|Δ| < 1e-6)',
              rel < 1e-6)
        check('A. RPE pairs exist / A. RPE 쌍 존재', ours['rpe_pairs'] > 0)

        # B. Rigid transform only (no noise) → both RPEs are 0 (only six-decimal TUM quantization error).
        # B. 강체 변환만 (노이즈 없음) → RPE 는 양쪽 모두 0 (TUM 6자리 양자화 오차만)
        rig_x = c * x - s * y + 5.0
        rig_y = s * x + c * y - 3.0
        write_tum(tmp / 'est.tum', t, rig_x, rig_y, yaw + theta)
        ours = run_eval(tmp)
        _, evo_rpe = evo_metrics(tmp / 'ref.tum', tmp / 'est.tum')
        print(f"  RPE  ours={ours['rpe_trans_rmse_m']:.3e}  evo={evo_rpe:.3e}")
        check('B. RPE ≈ 0 (eval_slam, < 1e-3)', ours['rpe_trans_rmse_m'] < 1e-3)
        check('B. RPE ≈ 0 (evo, < 1e-3)', evo_rpe < 1e-3)

    print()
    if all(CHECKS):
        print('EVAL_EVO_TEST_OK')
        return 0
    print(f'EVAL_EVO_TEST_FAILED ({CHECKS.count(False)})')
    return 1


if __name__ == '__main__':
    sys.exit(main())
