# UbeROS ROS 2 core container.
# Provides ROS middleware, colcon toolchain, rosbridge (browser <-> ROS graph),
# and ttyd (browser terminals). See WP-2 in docs/specs/01-Init-research.md.
#
# ROS_DISTRO is parameterized (default kilted). If SPIKE-A shows a Kilted
# package gap, switch ROS_DISTRO=jazzy in .env with no other edits (ADR-001).
ARG ROS_DISTRO=kilted
FROM ros:${ROS_DISTRO}-ros-base

# ROS_DISTRO is not automatically re-exposed after FROM; redeclare it.
ARG ROS_DISTRO
ENV ROS_DISTRO=${ROS_DISTRO}

# OCI provenance labels. UBEROS_VERSION defaults to `dev` for local builds and
# is overridden at release time (FR-A5). See docs/VERSIONING.md.
ARG UBEROS_VERSION=dev
LABEL org.opencontainers.image.version="${UBEROS_VERSION}" \
      org.opencontainers.image.title="uberos-ros" \
      org.opencontainers.image.source="https://github.com/jmservera/UbeROS"

# Install colcon toolchain, rosbridge, rosapi, and utilities.
# procps provides pgrep; curl/wget used by tooling and health probing.
#
# SLAM/Nav2 lab toolchain (workspace experiments): Nav2, SLAM Toolbox,
# TurtleBot3 (+Gazebo launch), xacro, ros_gz bridge/sim, teleop and Foxglove.
# Note: the stack's own gz sim still runs co-located with the bridge in the
# gazebo container (Theme E, FR-E6); the ros_gz packages here exist so a
# TurtleBot3 SLAM launch can spawn its own simulator inside this container.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3-colcon-common-extensions \
        python3-rosdep \
        python3-vcstool \
        ros-${ROS_DISTRO}-rosbridge-suite \
        ros-${ROS_DISTRO}-rosapi \
        ros-${ROS_DISTRO}-turtlesim \
        ros-${ROS_DISTRO}-nav2-bringup \
        ros-${ROS_DISTRO}-slam-toolbox \
        ros-${ROS_DISTRO}-turtlebot3 \
        ros-${ROS_DISTRO}-turtlebot3-gazebo \
        ros-${ROS_DISTRO}-xacro \
        ros-${ROS_DISTRO}-ros-gz-bridge \
        ros-${ROS_DISTRO}-ros-gz-sim \
        ros-${ROS_DISTRO}-teleop-twist-keyboard \
        ros-${ROS_DISTRO}-foxglove-bridge \
        procps \
        tmux \
        curl \
        wget \
        ca-certificates \
    && (rosdep init 2>/dev/null || true) \
    && rm -rf /var/lib/apt/lists/*

# Install ttyd (browser terminal over WebSocket) for the selected architecture.
# TARGETARCH is provided by BuildKit; map it to ttyd's asset naming (RISK-7).
ARG TTYD_VERSION=1.7.7
ARG TARGETARCH
RUN set -eux; \
    case "${TARGETARCH}" in \
        amd64) TTYD_ARCH="x86_64" ;; \
        arm64) TTYD_ARCH="aarch64" ;; \
        *) echo "Unsupported TARGETARCH: ${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    wget -qO /usr/local/bin/ttyd \
        "https://github.com/tsl0922/ttyd/releases/download/${TTYD_VERSION}/ttyd.${TTYD_ARCH}"; \
    chmod +x /usr/local/bin/ttyd; \
    ttyd --version

RUN mkdir -p /ros_ws/src
WORKDIR /ros_ws

COPY config/dds_discovery.xml /etc/ros/dds_discovery.xml
COPY config/dds_discovery_fastdds2.xml /etc/ros/dds_discovery_fastdds2.xml
# Fast DDS 3.x (Kilted+) and 2.x (Jazzy) use different discoveryServersList syntax.
# Select the active profile to match ROS_DISTRO at build time.
# Fast DDS 3.x(Kilted+)와 2.x(Jazzy)는 discoveryServersList 문법이 다르다.
# 빌드 시점의 ROS_DISTRO 에 맞는 프로필을 active 파일로 선택한다.
RUN if [ "${ROS_DISTRO}" = "jazzy" ]; then \
        cp /etc/ros/dds_discovery_fastdds2.xml /etc/ros/dds_discovery_active.xml; \
    else \
        cp /etc/ros/dds_discovery.xml /etc/ros/dds_discovery_active.xml; \
    fi
COPY entrypoint.sh /entrypoint.sh
COPY tmux.conf /root/.tmux.conf
COPY uberos-term.sh /usr/local/bin/uberos-term
RUN chmod +x /entrypoint.sh /usr/local/bin/uberos-term

ENV ROS_DOMAIN_ID=42
ENV RMW_IMPLEMENTATION=rmw_fastrtps_cpp
ENV FASTDDS_DEFAULT_PROFILES_FILE=/etc/ros/dds_discovery_active.xml

# rosbridge WebSocket and ttyd. Exposed for inter-container use only; the proxy
# is the sole ingress and these ports must never be host-published.
EXPOSE 9090 7681

ENTRYPOINT ["/entrypoint.sh"]
