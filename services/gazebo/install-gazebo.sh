#!/usr/bin/env bash
set -euo pipefail

ros_distro="$1"
gz_release="$2"
stage="$3"

if [[ ! -f "/opt/ros/${ros_distro}/setup.bash" ]]; then
    echo "ERROR: the Gazebo base image does not contain ROS ${ros_distro}" >&2
    exit 1
fi

case "${ros_distro}:${gz_release}" in
    jazzy:|jazzy:harmonic|kilted:|kilted:ionic)
        mode=default
        ;;
    kilted:harmonic)
        mode=harmonic
        ;;
    *)
        echo "ERROR: unsupported ROS/Gazebo combination: ${ros_distro}/${gz_release:-default}" >&2
        echo "Supported: jazzy/harmonic, kilted/ionic, kilted/harmonic." >&2
        exit 1
        ;;
esac

case "${stage}:${mode}" in
    prepare:default)
        apt-get update
        apt-get install -y --no-install-recommends procps ca-certificates \
            "ros-${ros_distro}-ros-gz" \
            "ros-${ros_distro}-gz-launch-vendor"
        find /var/lib/apt/lists -maxdepth 1 -type f -delete
        ;;
    prepare:harmonic)
        . /etc/os-release
        if [[ "${ID:-}" != ubuntu || "${VERSION_CODENAME:-}" != noble ]]; then
            echo "ERROR: Kilted/Harmonic requires an Ubuntu Noble ROS base image" >&2
            exit 1
        fi
        apt-get update
        apt-get install -y --no-install-recommends procps ca-certificates curl gnupg
        curl -fsSL https://packages.osrfoundation.org/gazebo.gpg \
            -o /usr/share/keyrings/pkgs-osrf-archive-keyring.gpg
        echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/pkgs-osrf-archive-keyring.gpg] https://packages.osrfoundation.org/gazebo/ubuntu-stable noble main" \
            > /etc/apt/sources.list.d/gazebo-stable.list
        apt-get update
        apt-get install -y --no-install-recommends gz-harmonic
        ;;
    bridge:default)
        ;;
    bridge:harmonic)
        mkdir -p /tmp/uberos-bridge/src
        cd /tmp/uberos-bridge
        for package in gz_cmake gz_tools gz_utils gz_math gz_msgs gz_transport; do
            git clone --depth 1 --branch jazzy \
                "https://github.com/gazebo-release/${package}_vendor.git" \
                "src/${package}_vendor"
        done
        git clone --depth 1 --branch kilted \
            https://github.com/gazebosim/ros_gz.git src/ros_gz

        set +u
        # shellcheck source=/dev/null
        source "/opt/ros/${ros_distro}/setup.bash"
        set -u
        export GZ_BUILD_FROM_SOURCE=
        export GZ_RELAX_VERSION_MATCH=1
        export MAKEFLAGS=-j2
        rosdep update --rosdistro "${ros_distro}"
        rosdep install -y --rosdistro "${ros_distro}" --ignore-src \
            --from-paths src/gz_cmake_vendor src/gz_tools_vendor \
            src/gz_utils_vendor src/gz_math_vendor src/gz_msgs_vendor \
            src/gz_transport_vendor src/ros_gz/ros_gz_bridge src/ros_gz/ros_gz_interfaces
        colcon build --executor sequential --merge-install --install-base /opt/uberos-bridge \
            --packages-up-to ros_gz_bridge --cmake-args -DBUILD_TESTING=OFF
        cd /
        rm -rf /tmp/uberos-bridge
        find /var/lib/apt/lists -maxdepth 1 -type f -delete
        ;;
    *)
        echo "ERROR: invalid Gazebo installation stage: ${stage}" >&2
        exit 1
        ;;
esac
