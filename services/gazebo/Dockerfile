# Gazebo, its WebSocket server, and the ROS bridge use the same release.
ARG ROS_DISTRO=kilted
ARG GAZEBO_BASE_IMAGE=ros:${ROS_DISTRO}-ros-base
# hadolint ignore=DL3006
FROM ${GAZEBO_BASE_IMAGE}

SHELL ["/bin/bash", "-o", "pipefail", "-c"]

ARG ROS_DISTRO
ARG GZ_RELEASE=
ARG GAZEBO_EXPERIMENTAL=0
ARG GZ_VENDOR_REF=
ENV ROS_DISTRO=${ROS_DISTRO}

ARG UBEROS_VERSION=dev
LABEL org.opencontainers.image.version="${UBEROS_VERSION}" \
      org.opencontainers.image.title="uberos-gazebo" \
      org.opencontainers.image.source="https://github.com/jmservera/UbeROS"

COPY install-gazebo.sh /tmp/install-gazebo.sh
RUN bash /tmp/install-gazebo.sh "${ROS_DISTRO}" "${GZ_RELEASE}" prepare "${GAZEBO_EXPERIMENTAL}" "${GZ_VENDOR_REF}"
RUN bash /tmp/install-gazebo.sh "${ROS_DISTRO}" "${GZ_RELEASE}" bridge "${GAZEBO_EXPERIMENTAL}" "${GZ_VENDOR_REF}" \
    && rm /tmp/install-gazebo.sh

# --- Theme E: ros_gz bridge (FR-E1/FR-E4/FR-E5) -------------------------------
# The Gazebo `-full` base is NOT a ROS image, so add the packages.ros.org apt
# repo (signed-by keyring, no apt-key) and install the ros_gz BRIDGE only.
#
# We install `ros-${ROS_DISTRO}-ros-gz-bridge` rather than the full `ros-gz`
# metapackage on purpose (FR-E5): the bridge is the ONLY ros_gz component this
# container runs, and it depends solely on the gz-transport/gz-msgs stack for
# the PINNED Gazebo release — which the kilted<->ionic pairing makes identical
# to the Gazebo already in the base image, so apt resolves ONE Gazebo version
# and never pulls a second. The full metapackage would drag in ros_gz_sim /
# ros_gz_image (a redundant sim launcher + camera-render deps) that this
# headless, client-rendered path does not need. Keep ROS_DISTRO<->GZ_RELEASE
# pinned to kilted<->ionic (FR-E5); changing one without the other can pull a
# mismatched Gazebo.
RUN . /etc/os-release \
    && UBUNTU_CODENAME="${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}" \
    && test -n "${UBUNTU_CODENAME}" \
    && curl -fsSL https://raw.githubusercontent.com/ros/rosdistro/master/ros.key \
        | gpg --dearmor -o /usr/share/keyrings/ros-archive-keyring.gpg \
    # NOTE: HTTP is intentional here. In this environment the HTTPS endpoint
    # fails certificate principal validation (`SEC_E_WRONG_PRINCIPAL`), while
    # HTTP works reliably for apt index retrieval.
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=/usr/share/keyrings/ros-archive-keyring.gpg] http://packages.ros.org/ros2/ubuntu ${UBUNTU_CODENAME} main" \
        > /etc/apt/sources.list.d/ros2.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        ros-${ROS_DISTRO}-ros-gz-bridge \
    && rm -rf /var/lib/apt/lists/*

# ROS_DISCOVERY_SERVER and ROS_DOMAIN_ID are supplied by compose so the bridge
# joins the ROS graph over unicast (FR-E3/FR-E4, RISK-4).

COPY config/ros_gz_bridge.yaml /etc/uberos/ros_gz_bridge.yaml
COPY config/fuel.yaml /root/.gz/fuel/config.yaml
ENV GZ_SIM_RESOURCE_PATH=/simulation/models:/simulation/worlds

COPY config/websocket.gzlaunch /etc/uberos/websocket.gzlaunch
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 9002
ENTRYPOINT ["/entrypoint.sh"]
