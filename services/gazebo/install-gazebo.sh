#!/usr/bin/env bash
set -euo pipefail

ros_distro="$1"
gz_release="$2"
stage="$3"
experimental="${4:-0}"
vendor_ref="${5:-}"

if [[ "${experimental}" != 0 && "${experimental}" != 1 ]]; then
    echo "ERROR: GAZEBO_EXPERIMENTAL must be 0 or 1" >&2
    exit 1
fi

if [[ -n "${vendor_ref}" && "${experimental}" != 1 ]]; then
    echo "ERROR: GZ_VENDOR_REF requires GAZEBO_EXPERIMENTAL=1" >&2
    exit 1
fi

if [[ -n "${gz_release}" && ! "${gz_release}" =~ ^[a-z][a-z0-9-]*$ ]]; then
    echo "ERROR: invalid Gazebo release: ${gz_release}" >&2
    exit 1
fi

if [[ ! -f "/opt/ros/${ros_distro}/setup.bash" ]]; then
    echo "ERROR: the Gazebo base image does not contain ROS ${ros_distro}" >&2
    exit 1
fi

case "${ros_distro}:${gz_release}" in
    jazzy:|jazzy:harmonic|kilted:|kilted:ionic)
        mode=default
        ;;
    kilted:harmonic)
        mode=source
        ;;
    *)
        if [[ "${experimental}" != 1 ]]; then
            echo "ERROR: unsupported ROS/Gazebo combination: ${ros_distro}/${gz_release:-default}" >&2
            echo "Tested: jazzy/harmonic, kilted/ionic, kilted/harmonic. Set GAZEBO_EXPERIMENTAL=1 to attempt other combinations." >&2
            exit 1
        fi
        echo "WARNING: attempting untested ROS/Gazebo combination: ${ros_distro}/${gz_release:-default}" >&2
        if [[ -z "${gz_release}" ]]; then
            mode=default
        else
            mode=source
        fi
        ;;
esac

if [[ "${mode}" == default && -n "${vendor_ref}" ]]; then
    echo "ERROR: GZ_VENDOR_REF applies only to source-built, non-default pairings" >&2
    exit 1
fi

if [[ "${mode}" == source && -z "${vendor_ref}" ]]; then
    case "${gz_release}" in
        harmonic) vendor_ref=jazzy ;;
        ionic) vendor_ref=kilted ;;
        jetty) vendor_ref=lyrical ;;
        *)
            echo "ERROR: set GZ_VENDOR_REF to the Gazebo vendor branch matching ${gz_release}" >&2
            exit 1
            ;;
    esac
fi

case "${stage}:${mode}" in
    prepare:default)
        apt-get update
        apt-get install -y --no-install-recommends procps ca-certificates \
            "ros-${ros_distro}-ros-gz" \
            "ros-${ros_distro}-gz-launch-vendor"
        find /var/lib/apt/lists -maxdepth 1 -type f -delete
        ;;
    prepare:source)
        . /etc/os-release
        if [[ "${ID:-}" != ubuntu || -z "${VERSION_CODENAME:-}" ]]; then
            echo "ERROR: source-built Gazebo combinations require an Ubuntu ROS base image" >&2
            exit 1
        fi
        if [[ "${ros_distro}:${gz_release}" == kilted:harmonic && "${VERSION_CODENAME}" != noble ]]; then
            echo "ERROR: Kilted/Harmonic requires an Ubuntu Noble ROS base image" >&2
            exit 1
        fi
        apt-get update
        apt-get install -y --no-install-recommends procps ca-certificates curl gnupg
        curl -fsSL https://packages.osrfoundation.org/gazebo.gpg \
            -o /usr/share/keyrings/pkgs-osrf-archive-keyring.gpg
        echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/pkgs-osrf-archive-keyring.gpg] https://packages.osrfoundation.org/gazebo/ubuntu-stable ${VERSION_CODENAME} main" \
            > /etc/apt/sources.list.d/gazebo-stable.list
        apt-get update
        apt-get install -y --no-install-recommends "gz-${gz_release}"
        ;;
    bridge:default)
        ;;
    bridge:source)
        mkdir -p /tmp/uberos-bridge/src
        cd /tmp/uberos-bridge
        for package in gz_cmake gz_tools gz_utils gz_math gz_msgs gz_transport; do
            git clone --depth 1 --branch "${vendor_ref}" \
                "https://github.com/gazebo-release/${package}_vendor.git" \
                "src/${package}_vendor"
        done
        git clone --depth 1 --branch "${ros_distro}" \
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
