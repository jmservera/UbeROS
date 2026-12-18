#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "${root}"

config="$(ROS_DISTRO=jazzy GZ_RELEASE='' GAZEBO_BASE_IMAGE='' \
    docker compose --env-file .env.example config --format json)"
printf '%s' "${config}" | python3 -c '
import json, sys
args = json.load(sys.stdin)["services"]["gazebo"]["build"]["args"]
assert args["ROS_DISTRO"] == "jazzy", args
assert args["GZ_RELEASE"] == "", args
assert args["GAZEBO_BASE_IMAGE"] == "ros:jazzy-ros-base", args
'

log="$(mktemp)"
trap 'rm -f "${log}"' EXIT

if docker build --progress=plain --build-arg ROS_DISTRO=jazzy \
    --build-arg GZ_RELEASE=ionic services/gazebo >"${log}" 2>&1; then
    echo "Expected Jazzy/Ionic to be rejected" >&2
    exit 1
fi
if ! grep -q 'unsupported ROS/Gazebo combination: jazzy/ionic' "${log}"; then
    cat "${log}" >&2
    exit 1
fi

if docker build --progress=plain --build-arg ROS_DISTRO=jazzy \
    --build-arg GAZEBO_BASE_IMAGE=ros:kilted-ros-base \
    services/gazebo >"${log}" 2>&1; then
    echo "Expected a mismatched ROS base image to be rejected" >&2
    exit 1
fi
if ! grep -q 'base image does not contain ROS jazzy' "${log}"; then
    cat "${log}" >&2
    exit 1
fi

echo "Gazebo build configuration checks passed."
