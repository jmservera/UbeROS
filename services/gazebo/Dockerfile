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
