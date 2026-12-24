#!/usr/bin/env python3
"""Unit tests for gt_logger.parse_stream / sort_output (no ROS or gz required).
gt_logger.parse_stream / sort_output 단위 테스트 (ROS·gz 불필요).

Synthesize gz topic text (protobuf text format) to verify model filtering,
top-level header stamps, ignoring nested headers, and chronological sorting.
gz 토픽 텍스트(protobuf text format)를 합성해 모델 필터링, 최상위 header
stamp 사용, 중첩 header 무시, 시간순 정렬을 검증한다.

Run: python3 test/test_gt_logger.py
실행: python3 test/test_gt_logger.py
"""
import io
import tempfile

from uberos_slam_tools import gt_logger

CHECKS = []


def check(name, ok):
    CHECKS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}")


MESSAGE = """header {
stamp {
sec: 1
nsec: 500000000
}
}
pose {
name: "turtlebot3_waffle"
position {
x: 5.50
y: 2.0
z: 0.0
}
orientation {
x: 0.0
y: 0.0
z: 0.0
w: 1.0
}
}
pose {
name: "other_robot"
position {
x: 9.0
y: 9.0
z: 0.0
}
}
"""

# Use only the top-level stamp even if a pose has its own header/stamp.
# pose 내부에 자체 header/stamp 가 있어도 최상위 stamp 만 시각으로 쓴다.
NESTED_HEADER = """header {
stamp {
sec: 3
nsec: 0
}
}
pose {
header {
stamp {
sec: 999
nsec: 0
}
}
name: "turtlebot3_waffle"
position {
x: 1.0
y: 0.0
z: 0.0
}
orientation {
w: 1.0
}
}
"""


def parse(text, model):
    out = io.StringIO()
    gt_logger.parse_stream(io.StringIO(text), model, out)
    return out.getvalue()


def main():
    lines = parse(MESSAGE, 'turtlebot3_waffle')
    check('Record only the target model / 대상 모델만 기록', lines.count('\n') == 1)
    check('Use top-level header stamp (1.5s) / 최상위 header stamp 사용 (1.5s)',
          lines.split()[0] == '1.500000')
    check('Position/quaternion format / 위치/쿼터니언 포맷',
          lines.split()[1:] == ['5.500000', '2.000000', '0.000000',
                               '0.000000', '0.000000', '0.000000', '1.000000'])

    nested = parse(NESTED_HEADER, 'turtlebot3_waffle')
    check('Do not use nested pose header as timestamp / 중첩 pose header 를 시각으로 쓰지 않음',
          nested.split()[0] == '3.000000')

    check('Empty output when only other models exist / 다른 모델만 있으면 빈 출력',
          parse(MESSAGE, 'no_such_model') == '')

    with tempfile.NamedTemporaryFile('w', suffix='.tum', delete=False,
                                    encoding='utf-8') as handle:
        handle.write('2.0 0 0 0 0 0 0 1\n0.5 0 0 0 0 0 0 1\n1.0 0 0 0 0 0 0 1\n')
        path = handle.name
    gt_logger.sort_output(path)
    with open(path, encoding='utf-8') as handle:
        stamps = [line.split()[0] for line in handle if line.strip()]
    check('sort_output chronological sorting / sort_output 시간순 정렬',
          stamps == ['0.5', '1.0', '2.0'])

    print()
    if all(CHECKS):
        print('GT_LOGGER_TEST_OK')
        return 0
    print(f'GT_LOGGER_TEST_FAILED ({CHECKS.count(False)})')
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
