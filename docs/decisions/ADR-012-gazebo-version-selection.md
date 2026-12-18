# ADR-012: Gazebo Version Selection

- Status: Accepted — Implemented
- Implementation: `compose.yaml` and `services/gazebo/Dockerfile`
- Date: 2026-12-18
- Deciders: jmservera (product)
- Related: ADR-001, PRD 003 FR-E5

## Context

ADR-001 established Kilted as the baseline but also describes Jazzy/Ionic as
a fallback. The upstream ROS/Gazebo compatibility table instead recommends
Jazzy/Harmonic. A Gazebo image based on Ubuntu Jammy cannot install the
Ubuntu Noble ROS Jazzy packages, even when both release names are correct.

## Decision

Keep Kilted as the default ROS distribution. Build the Gazebo service on a
configurable ROS base matching `ROS_DISTRO`, and install ROS's recommended
Gazebo packages when `GZ_RELEASE` is empty. Support explicit Jazzy/Harmonic
and Kilted/Ionic, plus Kilted/Harmonic with a bridge built against Harmonic.
Reject other combinations by default. An explicit experimental opt-in attempts
other combinations using OSRF packages and a source-built bridge, without
claiming compatibility.

This decision replaces ADR-001's Gazebo image and pairing statements, not its
choice of Kilted as the default ROS distribution.

## Consequences

- The ROS-recommended Gazebo version follows the selected ROS distribution.
- Kilted/Harmonic is a non-default combination and requires a source build.
- Experimental combinations may fail to build or run and require compatible
  Gazebo packages, vendor branches, and ROS bridge sources.
- Existing configurations that pair Jazzy with Ionic must be updated.
- Prebuilt release images cannot change ROS or Gazebo versions after build.
