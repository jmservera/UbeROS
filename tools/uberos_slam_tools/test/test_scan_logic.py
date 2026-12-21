#!/usr/bin/env python3
"""Unit tests for scan_logic.py (no ROS required).
scan_logic.py 단위 테스트 (ROS 불필요).

Ported from remrob-slam-lab (MIT): tests/test_ros_logic.py (scan_logic section)
Ported from remrob-slam-lab (MIT): tests/test_ros_logic.py (scan_logic 부분)
Run: python3 test/test_scan_logic.py
실행: python3 test/test_scan_logic.py
"""
import math

from uberos_slam_tools import scan_logic

CHECKS = []


def check(name, ok):
    CHECKS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}")


def main():
    inf = float('inf')

    # angle_min=-90°, inc=45° → -90, -45, 0, 45, 90 (sector ±0.6rad ≈ ±34°)
    ranges = [1.0, float('nan'), 0.3, 5.0, inf]
    d = scan_logic.closest_in_sector(ranges, -math.pi / 2, math.pi / 4, 0.1, 3.5, 0.6)
    check('closest_in_sector: exclude outside sector/nan / closest_in_sector: sector 밖/nan 제외',
          d == 0.3)
    check('closest_in_sector: exclude above range_max / closest_in_sector: range_max 초과 제외',
          scan_logic.closest_in_sector([5.0, 0.2], 0.0, 0.5, 0.1, 3.5, 0.6) == 0.2)
    check('closest_in_sector: empty scan is inf / closest_in_sector: 빈 스캔은 inf',
          scan_logic.closest_in_sector([], 0.0, 1.0, 0.1, 3.5, 0.6) == inf)
    check('closest_in_sector: exclude below range_min / closest_in_sector: range_min 미만 제외',
          scan_logic.closest_in_sector([0.05], 0.0, 1.0, 0.1, 3.5, 0.6) == inf)
    check('closest_in_sector: ignore rear rays / closest_in_sector: 뒤쪽 광선 무시',
          scan_logic.closest_in_sector([0.5], math.pi, 1.0, 0.1, 3.5, 0.6) == inf)
    check('closest_in_sector: normalize wrapped forward rays / '
          'closest_in_sector: 2π 경계를 넘는 전방 광선 정규화',
          scan_logic.closest_in_sector(
              [0.2], 2 * math.pi - 0.1, 0.1, 0.1, 3.5, 0.2) == 0.2)

    picks = []

    def pick():
        picks.append(1)
        return 1.0

    lin, ang, turn = scan_logic.avoid_command(0.2, 0.45, 0.0, 0.8, 0.15, 0.0, pick)
    check('avoid_command: obstacle → turn only + choose direction once / '
          'avoid_command: 장애물 → 회전만 + 방향 1회 선택',
          math.isclose(lin, 0.0) and math.isclose(ang, 0.8)
          and turn == 1.0 and len(picks) == 1)

    lin, ang, turn = scan_logic.avoid_command(0.2, 0.45, 1.0, 0.8, 0.15, 0.0, pick)
    check('avoid_command: keep direction while turning (no reselection) / '
          'avoid_command: 회전 중이면 방향 유지(재선택 없음)',
          turn == 1.0 and len(picks) == 1)

    lin, ang, turn = scan_logic.avoid_command(1.0, 0.45, 1.0, 0.8, 0.15, 0.2, pick)
    check('avoid_command: no obstacle → forward+bias, reset turn / '
          'avoid_command: 장애물 없음 → 직진+bias, turn 리셋',
          math.isclose(lin, 0.15) and math.isclose(ang, 0.2) and turn == 0.0)

    print()
    if all(CHECKS):
        print('SCAN_LOGIC_TEST_OK')
        return 0
    print(f'SCAN_LOGIC_TEST_FAILED ({CHECKS.count(False)})')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
