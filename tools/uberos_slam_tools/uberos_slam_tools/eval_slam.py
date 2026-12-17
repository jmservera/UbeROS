#!/usr/bin/env python3
"""Compute ATE/RPE by comparing TUM trajectories (est/ref).
TUM 궤적(est/ref)을 비교해 ATE/RPE 를 계산한다.

Usage:
사용:
  python3 scripts/eval_slam.py --est results/run/est.tum --ref results/run/ref.tum --out results/run

Output: <out>/metrics.md, <out>/metrics.csv
TUM files can also be evaluated with evo:
출력: <out>/metrics.md, <out>/metrics.csv
TUM 파일은 evo 로도 평가할 수 있다:
  evo_ape tum ref.tum est.tum -a
  evo_rpe tum ref.tum est.tum -d 1 -a

ATE: position error after Umeyama alignment (without scale).
RPE: relative displacement error at delta-second intervals (frame-independent; no alignment needed).
ATE: Umeyama(스케일 없음) 정렬 후 위치 오차.
RPE: delta 초 간격 상대 변위 오차 (프레임에 무관하므로 정렬 불필요).
"""
import argparse
import csv
import math
import os
import sys

try:
    import numpy as np
except ImportError:
    raise SystemExit('ERROR: numpy is required (sudo apt install python3-numpy) / '
                     'ERROR: numpy 가 필요합니다 (sudo apt install python3-numpy)') from None


def load_tum(path):
    """Read an eight-column TUM file; return an empty array for an empty file.
    Exit with a clear message on format errors.
    TUM(8열) 파일을 읽는다. 빈 파일은 빈 배열, 형식 오류는 명확한 메시지로 종료한다.
    """
    try:
        data = np.loadtxt(path, ndmin=2) if os.path.getsize(path) > 0 else np.empty((0, 8))
    except (OSError, ValueError) as exc:
        raise SystemExit(f'ERROR: Cannot read TUM file: {path} ({exc}) / '
                         f'ERROR: TUM 파일을 읽을 수 없음: {path} ({exc})') from None
    if data.size == 0:
        return np.empty((0, 8))
    if data.shape[1] != 8:
        raise SystemExit(
            f'ERROR: TUM requires 8 columns (t x y z qx qy qz qw): '
            f'{path} ({data.shape[1]} columns) / '
            f'ERROR: TUM 형식은 8열(t x y z qx qy qz qw)이어야 함: {path} ({data.shape[1]}열)')
    return data


def se2(rows):
    t = rows[:, 0]
    xy = rows[:, 1:3]
    yaw = 2.0 * np.arctan2(rows[:, 6], rows[:, 7])
    return t, xy, yaw


def associate(t_ref, t_est, max_dt):
    """Return the closest ref index for each est timestamp (-1 = no match).
    각 est 타임스탬프에 가장 가까운 ref 인덱스 (-1 = 매칭 없음).
    """
    idx = np.full(len(t_est), -1, dtype=int)
    j = 0
    for i, te in enumerate(t_est):
        while j + 1 < len(t_ref) and abs(t_ref[j + 1] - te) <= abs(t_ref[j] - te):
            j += 1
        if abs(t_ref[j] - te) <= max_dt:
            idx[i] = j
    return idx


def match_delta(t, i, delta, tol):
    """Return index j closest to delta seconds after t[i] (None outside tolerance tol).
    t[i] 로부터 delta 초에 가장 가까운 인덱스 j (허용 오차 tol 밖이면 None).

    Choosing the first point past delta can miss a closer next sample;
    advance while |t[j] - t[i] - delta| decreases.
    단순히 delta 를 처음 넘는 지점을 고르면 더 가까운 다음 샘플을 놓칠 수 있어
    |t[j] - t[i] - delta| 가 줄어드는 동안 전진한다.
    """
    j = i
    while j + 1 < len(t) and abs((t[j + 1] - t[i]) - delta) <= abs((t[j] - t[i]) - delta):
        j += 1
    if j == i or abs((t[j] - t[i]) - delta) > tol:
        return None
    return j


def umeyama_se2(src, dst):
    """Align with 2D rotation and translation, without scale (src -> dst).
    스케일 없는 2D 회전+평행이동 정렬 (src -> dst).
    """
    mu_s = src.mean(axis=0)
    mu_d = dst.mean(axis=0)
    s = src - mu_s
    d = dst - mu_d
    theta = math.atan2(
        float(np.sum(s[:, 0] * d[:, 1] - s[:, 1] * d[:, 0])),
        float(np.sum(s[:, 0] * d[:, 0] + s[:, 1] * d[:, 1])))
    c, sn = math.cos(theta), math.sin(theta)
    rot = np.array([[c, -sn], [sn, c]])
    trans = mu_d - rot @ mu_s
    return rot, trans, theta


def wrap(angle):
    return (angle + math.pi) % (2.0 * math.pi) - math.pi


def relative(xy_i, yaw_i, xy_j, yaw_j):
    """T_i^-1 * T_j (2D)."""
    c, s = math.cos(yaw_i), math.sin(yaw_i)
    dx = xy_j[0] - xy_i[0]
    dy = xy_j[1] - xy_i[1]
    return c * dx + s * dy, -s * dx + c * dy, wrap(yaw_j - yaw_i)


def compose(a, b):
    """Compose 2D poses a * b; each pose is (x, y, yaw).
    2D 포즈 합성 a * b. 각 포즈는 (x, y, yaw).
    """
    c, s = math.cos(a[2]), math.sin(a[2])
    return (a[0] + c * b[0] - s * b[1], a[1] + s * b[0] + c * b[1], wrap(a[2] + b[2]))


def inverse(a):
    """Invert a 2D pose.
    2D 포즈 역변환.
    """
    c, s = math.cos(a[2]), math.sin(a[2])
    return (-(c * a[0] + s * a[1]), -(-s * a[0] + c * a[1]), wrap(-a[2]))


def rmse(values):
    return float(np.sqrt(np.mean(np.square(values)))) if len(values) else float('nan')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--est', required=True, help='SLAM estimate TUM file / SLAM 추정 TUM 파일')
    parser.add_argument('--ref', required=True, help='Reference TUM file / 참조 TUM 파일')
    parser.add_argument('--out', required=True, help='Metrics output directory / metrics 출력 디렉터리')
    parser.add_argument('--ref-label', default='reference',
                        help='Reference description in metrics.md / metrics.md 에 표시할 참조 설명')
    parser.add_argument('--max-dt', type=float, default=0.05,
                        help='Maximum association time difference [s] / 연관 최대 시간차 [s]')
    parser.add_argument('--delta', type=float, default=1.0, help='RPE interval [s] / RPE 간격 [s]')
    parser.add_argument('--tol', type=float, default=0.1,
                        help='RPE interval tolerance [s] / RPE 간격 허용 오차 [s]')
    args = parser.parse_args()

    est_rows = load_tum(args.est)
    ref_rows = load_tum(args.ref)
    if len(est_rows) == 0 or len(ref_rows) == 0:
        raise SystemExit(f'ERROR: Empty trajectory (est={len(est_rows)}, ref={len(ref_rows)}) / '
                         f'ERROR: 궤적이 비어 있음 (est={len(est_rows)}, ref={len(ref_rows)})')

    t_e, xy_e, yaw_e = se2(est_rows)
    t_r, xy_r, yaw_r = se2(ref_rows)

    def finite_mask(t, xy, yaw):
        return np.isfinite(t) & np.isfinite(xy).all(axis=1) & np.isfinite(yaw)

    # Exclude NaN/inf poses (sensor drops, TF failures, etc.) that would corrupt alignment.
    # NaN/inf 포즈(센서 드롭, TF 실패 등)는 정렬을 오염시키므로 제외한다.
    for label, t, xy, yaw in (('est', t_e, xy_e, yaw_e), ('ref', t_r, xy_r, yaw_r)):
        mask = finite_mask(t, xy, yaw)
        if (~mask).any():
            print(f'WARN: Excluding {int((~mask).sum())} invalid (NaN/inf) poses from {label} / '
                  f'WARN: {label} 궤적에서 유효하지 않은(NaN/inf) 포즈 '
                  f'{int((~mask).sum())}개 제외', file=sys.stderr)
    mask_e = finite_mask(t_e, xy_e, yaw_e)
    mask_r = finite_mask(t_r, xy_r, yaw_r)
    t_e, xy_e, yaw_e = t_e[mask_e], xy_e[mask_e], yaw_e[mask_e]
    t_r, xy_r, yaw_r = t_r[mask_r], xy_r[mask_r], yaw_r[mask_r]
    if len(t_e) == 0 or len(t_r) == 0:
        raise SystemExit('ERROR: No valid poses (all NaN/inf) / '
                         'ERROR: 유효한 포즈가 없음 (전부 NaN/inf)')

    # Ensure time ordering (TF/GT streams may arrive out of order).
    # 시간 정렬 보장 (TF/GT 스트림 순서가 뒤섞일 수 있음)
    order_e = np.argsort(t_e)
    order_r = np.argsort(t_r)
    t_e, xy_e, yaw_e = t_e[order_e], xy_e[order_e], yaw_e[order_e]
    t_r, xy_r, yaw_r = t_r[order_r], xy_r[order_r], yaw_r[order_r]

    idx = associate(t_r, t_e, args.max_dt)
    mask = idx >= 0
    if mask.sum() < 10:
        raise SystemExit(f'ERROR: Too few associated poses ({int(mask.sum())}) / '
                         f'ERROR: 연관된 포즈가 너무 적음 ({int(mask.sum())})')

    t_m = t_e[mask]
    xy_e_m = xy_e[mask]
    yaw_e_m = yaw_e[mask]
    xy_r_m = xy_r[idx[mask]]
    yaw_r_m = yaw_r[idx[mask]]

    rot, trans, theta = umeyama_se2(xy_e_m, xy_r_m)
    aligned = (rot @ xy_e_m.T).T + trans
    err = np.linalg.norm(aligned - xy_r_m, axis=1)

    # RPE: compare est/ref relative displacements for the same associated pairs.
    # RPE: 같은 연관 쌍에 대해 est/ref 각각의 상대 변위를 비교
    trans_err, rot_err = [], []
    for i in range(len(t_m)):
        j = match_delta(t_m, i, args.delta, args.tol)
        if j is None:
            continue
        rel_e = relative(xy_e_m[i], yaw_e_m[i], xy_e_m[j], yaw_e_m[j])
        rel_r = relative(xy_r_m[i], yaw_r_m[i], xy_r_m[j], yaw_r_m[j])
        # Error = (ref relative displacement)^-1 * (est relative displacement).
        # 오차 = (ref 상대변위)^-1 * (est 상대변위)
        ex, ey, eth = compose(inverse(rel_r), rel_e)
        trans_err.append(math.hypot(ex, ey))
        rot_err.append(abs(eth))
    trans_err = np.array(trans_err)
    rot_err = np.array(rot_err)
    if len(trans_err) == 0:
        print('WARN: No pose pairs satisfy the RPE interval (delta) — rpe_* are nan / '
              'WARN: RPE 간격(delta)을 만족하는 포즈 쌍이 없음 — rpe_* 는 nan', file=sys.stderr)

    duration = float(t_m[-1] - t_m[0]) if len(t_m) > 1 else 0.0
    metrics = [
        ('matched_poses', int(mask.sum())),
        ('est_poses', int(len(t_e))),
        ('ref_poses', int(len(t_r))),
        ('duration_s', round(duration, 3)),
        ('ate_rmse_m', round(rmse(err), 6)),
        ('ate_mean_m', round(float(np.mean(err)), 6)),
        ('ate_max_m', round(float(np.max(err)), 6)),
        ('ate_std_m', round(float(np.std(err)), 6)),
        ('rpe_pairs', int(len(trans_err))),
        ('rpe_trans_rmse_m', round(rmse(trans_err), 6)),
        ('rpe_rot_rmse_deg', round(math.degrees(rmse(rot_err)), 6)),
        ('align_theta_deg', round(math.degrees(theta), 6)),
        ('align_tx_m', round(float(trans[0]), 6)),
        ('align_ty_m', round(float(trans[1]), 6)),
    ]

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, 'metrics.csv'), 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['metric', 'value'])
        writer.writerows(metrics)
    with open(os.path.join(args.out, 'metrics.md'), 'w', encoding='utf-8') as f:
        f.write('# SLAM experiment metrics\n\n')
        f.write(f'- estimate: `{args.est}`\n')
        f.write(f'- reference: `{args.ref}` ({args.ref_label})\n')
        f.write(f'- RPE delta: {args.delta}s\n\n')
        f.write('| metric | value |\n|---|---|\n')
        for key, value in metrics:
            f.write(f'| {key} | {value} |\n')

    for key, value in metrics:
        print(f'{key:>22}: {value}')


if __name__ == '__main__':
    main()
