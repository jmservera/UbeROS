#!/usr/bin/env python3
"""Unit tests for tum.py (no ROS required).
tum.py 단위 테스트 (ROS 불필요).

Run: python3 test/test_tum.py
실행: python3 test/test_tum.py
"""
import math

from uberos_slam_tools import tum

CHECKS = []


def check(name, ok):
    CHECKS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}")


def main():
    line = tum.format_line(1.5, 1.0, -2.0, 0.0, 0.0, 0.0, 0.0, 1.0)
    fields = line.split()
    check('tum: 8 fields + newline / tum: 8필드 + 개행', len(fields) == 8 and line.endswith('\n'))
    check('tum: value format (6 decimal places) / tum: 값 포맷(6자리 고정)',
          fields[0] == '1.500000' and fields[2] == '-2.000000'
          and fields[7] == '1.000000')
    check('tum: stamp_seconds',
          math.isclose(tum.stamp_seconds(2, 250_000_000), 2.25))

    print()
    if all(CHECKS):
        print('TUM_TEST_OK')
        return 0
    print(f'TUM_TEST_FAILED ({CHECKS.count(False)})')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
