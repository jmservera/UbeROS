# Connecting a Physical Robot with DDS

[English](physical-robot.en.md) | [한국어](physical-robot.md)

## Summary

WSL2 sits behind Windows NAT (`172.25.x.x` on this PC), so **DDS multicast discovery
does not pass between WSL2 and the robot**. The robot is therefore not visible with
the default settings. The solution is to extend the **Fast DDS Discovery Server +
unicast** model that UbeROS already uses internally to include the robot.

```
[Robot ROS 2 nodes] ─┐
                    ├─ unicast ─▶ [Discovery Server :11811] ◀─ unicast ─┐
[WSL UbeROS containers] ┘                                               │
                       (runs on the robot or a shared host) [Windows/WSL]
```

## Prerequisites

- The robot's ROS 2 uses **Fast DDS** (`rmw_fastrtps_cpp`), the same RMW as UbeROS.
- Both sides use the same `ROS_DOMAIN_ID` (default: 42).
- The robot and WSL must be **mutually reachable over UDP unicast**. Recommended:
  Tailscale (`100.x.y.z`) or the same LAN. This PC's Windows LAN address is
  `192.168.0.3`, and its Tailscale address inside WSL is `100.102.241.5`.

## Procedure

### 1. Choose a Discovery Server location

Run it somewhere both sides can reach. The most practical choices are:

- **On the robot** (recommended): the robot stays on and has a stable IP address.
- Or on a separate host/PC reachable from both the robot and WSL.

Start the server (if the Fast DDS CLI is available on the robot):

```bash
fastdds discovery -i 0 -l 0.0.0.0 -p 11811
```

To host it on the Windows PC, publish UDP 11811 to the host (the default stack
keeps it internal):

```bash
docker run -d --name dds-discovery -p 11811:11811/udp \
  ros:jazzy-ros-base fastdds discovery -i 0 -l 0.0.0.0 -p 11811
```

### 2. Firewall

- Allow inbound **UDP 11811** on the robot/host.
- With Tailscale, communication stays within the tailnet without opening additional ports.

### 3. Configure UbeROS

Set the server address in `.env`, then recreate the ROS container:

```bash
# Example: the robot's Tailscale address
UBEROS_DISCOVERY_SERVER_HOST=100.x.y.z
# Or a local LAN address
# UBEROS_DISCOVERY_SERVER_HOST=192.168.0.20
```

```bash
docker compose -f compose.yaml -f compose.override.wsl.yaml up -d ros
```

The entrypoint uses a copy of the active DDS profile
(`/tmp/dds_discovery_active.xml`), replacing its `discovery-server` address with
the specified host. It does not modify `/etc/ros`.

### 4. DDS profile on the robot

Example `robot_discovery.xml` for Fast DDS 2.x (such as Jazzy) on the robot:

```xml
<?xml version="1.0" encoding="UTF-8" ?>
<dds xmlns="http://www.eprosima.com/XMLSchemas/fastRTPS_Profiles">
  <profiles>
    <participant profile_name="robot_discovery_client" is_default_profile="true">
      <rtps>
        <builtin>
          <discovery_config>
            <discoveryProtocol>SUPER_CLIENT</discoveryProtocol>
            <discoveryServersList>
              <RemoteServer prefix="44.53.00.5f.45.50.52.4f.53.49.4d.41">
                <metatrafficUnicastLocatorList>
                  <locator>
                    <udpv4>
                      <address>100.x.y.z</address>
                      <port>11811</port>
                    </udpv4>
                  </locator>
                </metatrafficUnicastLocatorList>
              </RemoteServer>
            </discoveryServersList>
          </discovery_config>
        </builtin>
      </rtps>
    </participant>
  </profiles>
</dds>
```

On the robot:

```bash
export ROS_DOMAIN_ID=42
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export FASTDDS_DEFAULT_PROFILES_FILE=$PWD/robot_discovery.xml
# Then ros2 launch ...
```

Robots using Fast DDS 3.x (for example, Kilted) use the `<locator>` syntax in
`services/ros/config/dds_discovery.xml`.

### 5. Verify

```bash
# In the WSL/ROS container
ros2 node list                 # Robot nodes should be visible
ros2 topic list
ros2 topic echo /scan --once   # Robot lidar
ros2 topic echo /odom --once
```

The ROS Status panel in the browser also displays the node count.

> **Language options:** CLI/API diagnostics include both English and Korean.
> For SLAM experiments, the native SLAM Lab panel and standalone `/experiment/`
> web page offer English/Korean selectors. The initial language follows your
> browser locale; an explicit choice is saved when browser storage is available.

## Troubleshooting

| Symptom | Cause / action |
|---|---|
| No robot nodes are visible | Mismatched `ROS_DOMAIN_ID`, mismatched RMW (such as CycloneDDS), firewall blocking UDP 11811, or a typo in the server address |
| Only the server is visible, not the robot | The robot is not connected to the discovery server — check the robot profile path and `FASTDDS_DEFAULT_PROFILES_FILE` |
| Not visible from WSL only | Check that `ros` was recreated after setting `UBEROS_DISCOVERY_SERVER_HOST`, and inspect `/tmp/dds_discovery_active.xml` inside the container |
| Topics are visible but no data arrives | Possible QoS mismatch (reliability/durability) or firewall blocking data ports (arbitrary UDP ports) |
| Intermittent disconnections | Tailscale path quality or power saving, or an unstable robot network |

## Limitations

- **No real-time guarantees**: WSL2 does not guarantee real-time scheduling. It is
  suitable for teleoperation, monitoring, bag collection, and offline SLAM, but do
  not use it for safety-related control.
- **No security by default**: DDS authentication/encryption is not enabled by
  default. Use only on trusted networks (Tailscale/LAN); do not expose it to public networks.
- Multicast-based tools (some rviz plugins and default DDS discovery) do not work
  in this configuration.
