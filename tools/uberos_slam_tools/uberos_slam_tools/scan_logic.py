"""Pure logic from wander.py (no ROS dependency), covered by unit tests.
wander.py 의 순수 로직 (ROS 의존 없음) — 단위 테스트 대상.

Ported from remrob-slam-lab (MIT): scripts/scan_logic.py
Separating ROS plumbing (rclpy/topics) allows validation without rclpy.
ROS 배관(rclpy/토픽)과 분리해 두면 rclpy 없이 검증할 수 있다.
"""
import math


def closest_in_sector(ranges, angle_min, angle_increment, range_min, range_max, sector):
    """Return the minimum valid distance within front ±sector [rad], or inf if no valid rays.
    전방 ±sector [rad] 구간의 최소 유효 거리. 유효한 광선이 없으면 inf.
    """
    closest = float('inf')
    for i, r in enumerate(ranges):
        if not math.isfinite(r) or r < range_min or r > range_max:
            continue
        angle = angle_min + i * angle_increment
        angle = (angle + math.pi) % math.tau - math.pi
        if abs(angle) <= sector and r < closest:
            closest = r
    return closest


def avoid_command(front, clearance, turn, turn_speed, linear_speed, bias, pick_turn):
    """Choose a driving command from front distance → (linear.x, angular.z, turn state).
    전방 거리로 주행 명령을 결정한다 → (linear.x, angular.z, turn 상태).

    Drive forward (+bias) when clear; otherwise turn in place. Choose the turn
    direction once with pick_turn() when turn is 0, and keep it until the obstacle clears.
    장애물이 없으면 직진(+bias), 있으면 회전만 한다. 회전 방향은 turn 이 0 일 때
    pick_turn() 으로 한 번만 고르고, 장애물이 사라질 때까지 유지한다.
    """
    if front < clearance:
        if turn == 0.0:
            turn = pick_turn()
        return 0.0, turn * turn_speed, turn
    return linear_speed, bias, 0.0
