#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "${root}"

config="$(ROS_DISTRO=jazzy GZ_RELEASE='' GAZEBO_BASE_IMAGE='' GAZEBO_EXPERIMENTAL=0 GZ_VENDOR_REF='' \
    docker compose --env-file .env.example config --format json)"
printf '%s' "${config}" | python3 -c '
import json, sys
args = json.load(sys.stdin)["services"]["gazebo"]["build"]["args"]
assert args["ROS_DISTRO"] == "jazzy", args
assert args["GZ_RELEASE"] == "", args
assert args["GAZEBO_BASE_IMAGE"] == "ros:jazzy-ros-base", args
assert args["GAZEBO_EXPERIMENTAL"] == "0", args
assert args["GZ_VENDOR_REF"] == "", args
'

config="$(ROS_DISTRO=jazzy GZ_RELEASE=ionic GAZEBO_EXPERIMENTAL=1 GZ_VENDOR_REF=kilted \
    docker compose --env-file .env.example config --format json)"
printf '%s' "${config}" | python3 -c '
import json, sys
args = json.load(sys.stdin)["services"]["gazebo"]["build"]["args"]
assert args["GZ_RELEASE"] == "ionic", args
assert args["GAZEBO_EXPERIMENTAL"] == "1", args
assert args["GZ_VENDOR_REF"] == "kilted", args
'

log="$(mktemp)"
image="uberos-gazebo-build-test-$$:local"
cleanup() {
    rm -f "${log}"
    if docker image inspect "${image}" >/dev/null 2>&1; then
        docker image rm "${image}" >/dev/null
    fi
}
trap cleanup EXIT

docker build --progress=plain --build-arg ROS_DISTRO=kilted \
    --build-arg GZ_RELEASE='' --tag "${image}" services/gazebo
docker run --rm --network none --entrypoint bash "${image}" -c '
    set -e
    test "$(dpkg-query -W -f="\${db:Status-Status}" ros-kilted-ros-gz-bridge)" = installed
    apt-cache policy >/dev/null
    test -x /opt/ros/kilted/lib/ros_gz_bridge/parameter_bridge
'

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

if docker build --progress=plain --build-arg ROS_DISTRO=jazzy \
    --build-arg GZ_RELEASE=unlisted --build-arg GAZEBO_EXPERIMENTAL=1 \
    services/gazebo >"${log}" 2>&1; then
    echo "Expected an unknown Gazebo release without a vendor ref to be rejected" >&2
    exit 1
fi
if ! grep -q 'set GZ_VENDOR_REF to the Gazebo vendor branch matching unlisted' "${log}"; then
    cat "${log}" >&2
    exit 1
fi

if docker build --progress=plain --build-arg ROS_DISTRO=jazzy \
    --build-arg GAZEBO_EXPERIMENTAL=yes services/gazebo >"${log}" 2>&1; then
    echo "Expected an invalid experimental flag to be rejected" >&2
    exit 1
fi
if ! grep -q 'GAZEBO_EXPERIMENTAL must be 0 or 1' "${log}"; then
    cat "${log}" >&2
    exit 1
fi

if docker build --progress=plain --build-arg ROS_DISTRO=jazzy \
    --build-arg GZ_VENDOR_REF=kilted services/gazebo >"${log}" 2>&1; then
    echo "Expected a vendor override without experimental mode to be rejected" >&2
    exit 1
fi
if ! grep -q 'GZ_VENDOR_REF requires GAZEBO_EXPERIMENTAL=1' "${log}"; then
    cat "${log}" >&2
    exit 1
fi

docker run --rm --network none --entrypoint bash \
    -v "${root}/services/gazebo/install-gazebo.sh:/install-gazebo.sh:ro" \
    ros:jazzy-ros-base -c '
        apt-get() { printf "apt-get %s\n" "$*"; }
        curl() { :; }
        git() { printf "git %s\n" "$*"; mkdir -p "${@: -1}"; }
        rosdep() { :; }
        colcon() { :; }
        source /install-gazebo.sh jazzy unlisted prepare 1 custom-branch
        source /install-gazebo.sh jazzy unlisted bridge 1 custom-branch
    ' >"${log}" 2>&1
if ! grep -Fq 'apt-get install -y --no-install-recommends gz-unlisted' "${log}" ||
   ! grep -Fq -- '--branch custom-branch https://github.com/gazebo-release/gz_msgs_vendor.git' "${log}" ||
   ! grep -Fq -- '--branch jazzy https://github.com/gazebosim/ros_gz.git' "${log}"; then
    cat "${log}" >&2
    exit 1
fi

echo "Gazebo build configuration checks passed."
