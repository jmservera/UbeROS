#!/usr/bin/env python3
"""Obstacle-avoidance driving node for SLAM experiments.
장애물 회피 주행 노드 (SLAM 실험용).

Ported from remrob-slam-lab (MIT): scripts/wander.py
Publish /cmd_vel while avoiding obstacles using the minimum front distance on /scan.
The goal is autonomous movement to expand the map during SLAM experiments.
Seed-based randomness makes runs reproducible.
/scan 전방 최소 거리로 회피하며 /cmd_vel 을 발행한다. SLAM 실험에서 로봇을
스스로 움직여 지도를 넓히는 것이 목적이다. 시드 기반이라 재현 가능하다.
"""
import random

import rclpy
from geometry_msgs.msg import Twist
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from sensor_msgs.msg import LaserScan

from .scan_logic import avoid_command, closest_in_sector


class Wander(Node):
    def __init__(self):
        super().__init__('wander')
        self.declare_parameter('linear_speed', 0.15)
        self.declare_parameter('turn_speed', 0.8)
        self.declare_parameter('clearance', 0.45)
        self.declare_parameter('seed', 42)
        self.linear_speed = self.get_parameter('linear_speed').value
        self.turn_speed = self.get_parameter('turn_speed').value
        self.clearance = self.get_parameter('clearance').value
        self.rng = random.Random(self.get_parameter('seed').value)
        self.pub = self.create_publisher(Twist, '/cmd_vel', 10)
        self.create_subscription(LaserScan, '/scan', self.on_scan, 10)
        self.create_timer(0.1, self.on_timer)
        self.front = float('inf')
        # Front-sector half-angle [rad].
        self.sector = 0.6  # 전방 반각 [rad]
        self.turn = 0.0
        self.bias = 0.0
        self.ticks = 0

    def on_scan(self, msg):
        if not msg.ranges:
            return
        self.front = closest_in_sector(
            msg.ranges, msg.angle_min, msg.angle_increment,
            msg.range_min, msg.range_max, self.sector)

    def on_timer(self):
        if self.front >= self.clearance and self.ticks % 40 == 0:
            self.bias = self.rng.choice([-0.3, 0.0, 0.3])
        msg = Twist()
        msg.linear.x, msg.angular.z, self.turn = avoid_command(
            self.front, self.clearance, self.turn, self.turn_speed,
            self.linear_speed, self.bias,
            lambda: self.rng.choice([-1.0, 1.0]))
        self.pub.publish(msg)
        self.ticks += 1


def main():
    rclpy.init()
    node = Wander()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        # Publishing can fail if SIGINT has already shut down the context.
        # SIGINT 로 컨텍스트가 이미 종료된 경우 publish 가 실패할 수 있다.
        try:
            # Stop.
            node.pub.publish(Twist())  # 정지
        except Exception:  # noqa: BLE001
            pass
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
