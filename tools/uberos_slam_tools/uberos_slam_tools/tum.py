"""TUM trajectory format utilities (no ROS dependency), covered by unit tests.
TUM 궤적 형식 유틸 (ROS 의존 없음) — 단위 테스트 대상.

Keep the format in one place so pose_logger.py / gt_logger.py use the same format.
Format: timestamp tx ty tz qx qy qz qw
pose_logger.py / gt_logger.py 가 같은 포맷을 쓰도록 한 곳에 둔다.
형식: timestamp tx ty tz qx qy qz qw
"""
TUM_LINE = "{t:.6f} {x:.6f} {y:.6f} {z:.6f} {qx:.6f} {qy:.6f} {qz:.6f} {qw:.6f}\n"


def stamp_seconds(sec, nanosec):
    """Convert ROS time (sec, nanosec) to floating-point seconds.
    ROS 시간(sec, nanosec)을 초 단위 float 으로.
    """
    return sec + nanosec * 1e-9


def format_line(t, x, y, z, qx, qy, qz, qw):
    """Build one TUM line, including the newline.
    TUM 한 줄(개행 포함)을 만든다.
    """
    return TUM_LINE.format(t=t, x=x, y=y, z=z, qx=qx, qy=qy, qz=qz, qw=qw)
