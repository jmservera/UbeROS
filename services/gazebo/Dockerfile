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

ARG TTYD_VERSION=1.7.7
ARG TARGETARCH
# BuildKit named contexts are supplied by Compose and are not FROM aliases.
# hadolint ignore=DL3022
COPY --from=terminal /install.sh /tmp/install-terminal.sh
RUN bash /tmp/install-terminal.sh "${TARGETARCH}" "${TTYD_VERSION}" \
    && rm /tmp/install-terminal.sh
# hadolint ignore=DL3022
COPY --from=terminal /tmux.conf /root/.tmux.conf
# hadolint ignore=DL3022
COPY --from=terminal /uberos-term.sh /usr/local/bin/uberos-term
# hadolint ignore=DL3022
COPY --from=terminal /terminal-rc.bash /usr/local/share/uberos/terminal-rc.bash
RUN chmod +x /usr/local/bin/uberos-term
ENV UBEROS_TERMINAL_ENV=gazebo

COPY config/dds_discovery.xml /etc/ros/dds_discovery.xml
ENV FASTDDS_DEFAULT_PROFILES_FILE=/etc/ros/dds_discovery.xml

COPY config/ros_gz_bridge.yaml /etc/uberos/ros_gz_bridge.yaml
COPY config/fuel.yaml /root/.gz/fuel/config.yaml
ENV GZ_SIM_RESOURCE_PATH=/simulation/models:/simulation/worlds

COPY config/websocket.gzlaunch /etc/uberos/websocket.gzlaunch
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 9002 7681
ENTRYPOINT ["/entrypoint.sh"]
