#!/usr/bin/env python3
"""Record Gazebo ground truth (model world pose) in TUM format.
Gazebo ground-truth(model world pose)를 TUM 형식으로 기록한다.

Parse text output from `gz topic -e -t <gz_topic>` to save model_name's world pose.
`gz topic -e -t <gz_topic>` 의 텍스트 출력을 파싱해 model_name 의 월드 포즈를 저장한다.

Why parse directly: ros_gz_bridge's Pose_V -> TFMessage conversion reads
child_frame_id only from gz Header data, so Pose_V messages from SceneBroadcaster
produce empty frame names (ros_gz jazzy `geometry_msgs.cpp`).
왜 직접 파싱하는가: ros_gz_bridge 의 Pose_V -> TFMessage 변환은 child_frame_id 를
gz Header 의 data 에서만 읽기 때문에, SceneBroadcaster 가 보내는 Pose_V 는
frame 이름이 모두 빈 문자열로 변환된다 (ros_gz jazzy `geometry_msgs.cpp`).

Usage:
사용:
  python3 scripts/gt_logger.py --output results/run/gt.tum --model turtlebot3_waffle \
      --topic /world/default/pose/info

TUM format: timestamp tx ty tz qx qy qz qw
TUM 형식: timestamp tx ty tz qx qy qz qw
"""
import argparse
import signal
import subprocess
import sys

from .tum import format_line, stamp_seconds


def parse_stream(stream, model, handle):
    """Stream-parse gz topic text (protobuf text format), tracking nesting depth.
    gz 토픽 텍스트(protobuf text format)를 깊이 추적하며 스트리밍 파싱한다.

    Each pose may have its own header, so use only the top-level (depth 0)
    header stamp as the timestamp.
    pose 마다 자체 header 가 붙을 수 있으므로, 최상위(depth 0) header 의 stamp 만
    시각으로 사용한다.
    """
    stamp = {'sec': 0, 'nsec': 0}
    depth = 0
    section = ''
    pose = None
    for raw in stream:
        line = raw.strip()
        if not line:
            continue
        if line == 'header {' and depth == 0:
            section = 'header'
        elif line == 'stamp {' and depth == 1 and section == 'header':
            section = 'stamp'
        elif section == 'stamp' and depth == 2:
            if line.startswith('sec:'):
                stamp['sec'] = int(line.split(':', 1)[1])
            elif line.startswith('nsec:'):
                stamp['nsec'] = int(line.split(':', 1)[1])
        elif line == 'pose {' and depth == 0:
            pose = {'name': '', 'x': 0.0, 'y': 0.0, 'z': 0.0,
                    'qx': 0.0, 'qy': 0.0, 'qz': 0.0, 'qw': 1.0}
            section = 'pose'
        elif pose is not None and depth == 1:
            if line == 'position {':
                section = 'position'
            elif line == 'orientation {':
                section = 'orientation'
            elif section == 'pose' and line.startswith('name:'):
                pose['name'] = line.split('"')[1] if '"' in line else ''
        elif pose is not None and depth == 2 and section in ('position', 'orientation'):
            if line[:1] in ('x', 'y', 'z', 'w') and ':' in line:
                key, value = line.split(':', 1)
                prefix = 'q' if section == 'orientation' else ''
                pose[prefix + key] = float(value)

        depth += line.count('{') - line.count('}')
        if depth == 0:
            if pose is not None:
                if pose['name'] == model:
                    t = stamp_seconds(stamp['sec'], stamp['nsec'])
                    handle.write(format_line(
                        t, pose['x'], pose['y'], pose['z'],
                        pose['qx'], pose['qy'], pose['qz'], pose['qw']))
                    handle.flush()
                pose = None
            section = ''


def sort_output(path):
    """Sort TUM by timestamp because gz streams occasionally contain out-of-order messages.
    gz 스트림은 드물게 시간 역순 메시지를 포함하므로 TUM 을 시각순으로 정렬한다.
    """
    with open(path, encoding='utf-8') as handle:
        lines = [line for line in handle if line.strip()]
    lines.sort(key=lambda line: float(line.split()[0]))
    with open(path, 'w', encoding='utf-8') as handle:
        handle.writelines(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--model', default='turtlebot3_waffle')
    parser.add_argument('--topic', default='/world/default/pose/info')
    args = parser.parse_args()

    try:
        proc = subprocess.Popen(
            ['gz', 'topic', '-e', '-t', args.topic],
            stdout=subprocess.PIPE, text=True, bufsize=1)
    except FileNotFoundError:
        raise SystemExit('ERROR: gz command not found (Gazebo missing; check PATH) / '
                         'ERROR: gz 명령을 찾을 수 없음 (Gazebo 미설치 또는 PATH 확인)') from None

    def stop(_signum, _frame):
        proc.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    with open(args.output, 'w', encoding='utf-8') as handle:
        try:
            parse_stream(proc.stdout, args.model, handle)
        except KeyboardInterrupt:
            pass
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
    sort_output(args.output)

    with open(args.output, encoding='utf-8') as handle:
        count = sum(1 for line in handle if line.strip())
    if count == 0:
        print(f'[Warning] gt.tum is empty: no pose for model "{args.model}" found on '
              f'{args.topic} (check gz format changes or world/model names). '
              'slam_experiment.sh falls back to odometry. / '
              f'[경고] gt.tum 이 비었습니다: 모델 "{args.model}" 포즈를 '
              f'{args.topic} 에서 찾지 못했습니다 (gz 포맷 변경 또는 월드/모델 이름 확인). '
              'slam_experiment.sh 는 오도메트리로 폴백합니다.', file=sys.stderr)
        return 1
    print(f'gt.tum: {count} poses ({args.model})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
