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

COPY config/dds_discovery.xml /etc/ros/dds_discovery.xml
COPY config/dds_discovery_fastdds2.xml /etc/ros/dds_discovery_fastdds2.xml
# Fast DDS 3.x (Kilted+) and 2.x (Jazzy) use different discoveryServersList syntax.
# Fast DDS 3.x(Kilted+)와 2.x(Jazzy)는 discoveryServersList 문법이 다르다.
RUN if [ "${ROS_DISTRO}" = "jazzy" ]; then \
        cp /etc/ros/dds_discovery_fastdds2.xml /etc/ros/dds_discovery_active.xml; \
    else \
        cp /etc/ros/dds_discovery.xml /etc/ros/dds_discovery_active.xml; \
    fi
ENV FASTDDS_DEFAULT_PROFILES_FILE=/etc/ros/dds_discovery_active.xml

COPY config/ros_gz_bridge.yaml /etc/uberos/ros_gz_bridge.yaml
COPY config/fuel.yaml /root/.gz/fuel/config.yaml
ENV GZ_SIM_RESOURCE_PATH=/simulation/models:/simulation/worlds

COPY config/websocket.gzlaunch /etc/uberos/websocket.gzlaunch
COPY entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 9002
ENTRYPOINT ["/entrypoint.sh"]
