# 물리 로봇 DDS 연결

[English](physical-robot.en.md) | [한국어](physical-robot.md)

## 요약

WSL2는 Windows NAT(이 PC 기준 `172.25.x.x`) 뒤에 있어 **DDS 멀티캐스트 발견이 로봇과
오가지 않는다**. 따라서 기본 설정 그대로는 로봇이 보이지 않는다. 해결책은 UbeROS가
내부적으로 이미 쓰는 **Fast DDS Discovery Server + 유니캐스트** 모델을 로봇까지
확장하는 것이다.

```
[로봇 ROS 2 노드] ─┐
                   ├─ unicast ─▶ [Discovery Server :11811] ◀─ unicast ─┐
[WSL UbeROS 컨테이너] ┘                                                  │
                     (로봇 또는 공용 호스트에서 실행)  [Windows/WSL]
```

## 전제 조건

- 로봇 ROS 2가 **Fast DDS** (`rmw_fastrtps_cpp`) 사용 (UbeROS와 동일 RMW).
- 양쪽 `ROS_DOMAIN_ID` 동일 (기본 42).
- 로봇과 WSL이 **UDP 유니캐스트로 서로 도달 가능**해야 함. 권장: Tailscale
  (`100.x.y.z`) 또는 같은 LAN. 이 PC의 Windows LAN 주소는 `192.168.0.3`,
  WSL 내 Tailscale 주소는 `100.102.241.5`이다.

## 절차

### 1. Discovery Server 위치 결정

양쪽이 접근 가능한 한 곳에서 실행한다. 가장 현실적인 선택:

- **로봇에서 실행** (권장): 로봇은 항상 켜져 있고 IP가 안정적이다.
- 또는 로봇·WSL 모두 도달 가능한 별도 호스트/PC.

서버 실행 (로봇에 Fast DDS CLI가 있을 때):

```bash
fastdds discovery -i 0 -l 0.0.0.0 -p 11811
```

Windows PC에 두려면 UDP 11811을 호스트에 게시해야 한다(기본 스택은 내부 전용):

```bash
docker run -d --name dds-discovery -p 11811:11811/udp \
  ros:jazzy-ros-base fastdds discovery -i 0 -l 0.0.0.0 -p 11811
```

### 2. 방화벽

- 로봇/호스트에서 **UDP 11811** 인바운드 허용.
- Tailscale 사용 시 별도 포트 개방 없이 tailnet 내에서 통신한다.

### 3. UbeROS 설정

`.env`에 서버 주소를 넣고 ROS 컨테이너를 재생성한다:

```bash
# Example: the robot's Tailscale address
# 예: 로봇의 Tailscale 주소
UBEROS_DISCOVERY_SERVER_HOST=100.x.y.z
# Or a local LAN address
# 또는 로컬 LAN 주소
# UBEROS_DISCOVERY_SERVER_HOST=192.168.0.20
```

```bash
docker compose -f compose.yaml -f compose.override.wsl.yaml up -d ros
```

엔트리포인트가 active DDS 프로필의 `discovery-server` 주소를 지정한 호스트로 바꾼
사본(`/tmp/dds_discovery_active.xml`)을 사용한다. `/etc/ros` 는 건드리지 않는다.

### 4. 로봇 측 DDS 프로필

로봇에서 Fast DDS 2.x(Jazzy 등)용 프로필 예시 `robot_discovery.xml`:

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

로봇에서:

```bash
export ROS_DOMAIN_ID=42
export RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export FASTDDS_DEFAULT_PROFILES_FILE=$PWD/robot_discovery.xml
# Then ros2 launch ...
# 이후 ros2 launch ...
```

Fast DDS 3.x(예: Kilted) 로봇은 `<locator>` 형식의
`services/ros/config/dds_discovery.xml` 문법을 사용한다.

### 5. 확인

```bash
# In the WSL/ROS container
# WSL/ROS 컨테이너에서
# Robot nodes should be visible
ros2 node list                 # 로봇 노드가 보여야 함
ros2 topic list
# Robot lidar
ros2 topic echo /scan --once   # 로봇 라이다
ros2 topic echo /odom --once
```

브라우저의 ROS Status 패널에도 노드 수가 표시된다.

> **Language options:** CLI/API diagnostics include both English and Korean.
> For SLAM experiments, the native SLAM Lab panel and standalone `/experiment/`
> web page offer English/Korean selectors. The initial language follows your
> browser locale; an explicit choice is saved when browser storage is available.

## 트러블슈팅

| 증상 | 원인 / 조치 |
|---|---|
| 로봇 노드가 전혀 안 보임 | `ROS_DOMAIN_ID` 불일치, RMW 불일치(CycloneDDS 등), 방화벽 UDP 11811, 서버 주소 오타 |
| 서버만 보이고 로봇은 안 보임 | 로봇이 discovery server에 연결되지 않음 — 로봇 프로필 경로·`FASTDDS_DEFAULT_PROFILES_FILE` 확인 |
| WSL에서만 안 보임 | `UBEROS_DISCOVERY_SERVER_HOST` 설정 후 `ros` 재생성 여부, 컨테이너 내 `/tmp/dds_discovery_active.xml` 확인 |
| 토픽은 보이는데 데이터가 안 옴 | QoS 불일치(신뢰성/내구성), 방화벽의 데이터 포트(UDP 임의 포트) 차단 가능성 |
| 간헐적으로 끊김 | Tailscale 경로 품질·절전, 로봇 네트워크 불안정 |

## 한계

- **실시간성 없음**: WSL2는 실시간 스케줄링을 보장하지 않는다. 텔레옵·모니터링·bag
  수집·오프라인 SLAM에는 적합하지만 안전 관련 제어에는 쓰지 않는다.
- **보안 없음**: DDS에는 인증/암호화가 기본 미적용이다. 신뢰할 수 있는 네트워크
  (Tailscale/LAN)에서만 사용하고, 공용망에 노출하지 않는다.
- 멀티캐스트 기반 도구(일부 rviz 플러그인, 기본 DDS 발견)는 이 구성에서 동작하지 않는다.
