# WSL2 다중 ROS2 환경 운영 규칙

[English](wsl2-multi-ros-operations.en.md) | [한국어](wsl2-multi-ros-operations.md)

이 PC(Windows + WSL2)에서 UbeROS, remrob-slam-lab, 네이티브 ROS 2가 공존할 때
지켜야 하는 규칙을 정리한다. 수치는 실제 환경에서 확인한 값이다.

> **Language options:** the native SLAM Lab panel and standalone `/experiment/`
> web page offer English/Korean selectors. The initial language follows your
> browser locale; an explicit choice is saved when browser storage is available.
> CLI/API diagnostics include both English and Korean.

## 1. 환경 요약

| 항목 | 값 |
|---|---|
| 호스트 | Windows 11, Ryzen 5 2600 (6C/12T), RAM 16GB, GTX 1060 3GB |
| WSL2 | Ubuntu 24.04.5, 커널 6.18, WSL2 상한 **8GB / 4 vCPU / swap 8GB** (`.wslconfig`) |
| Docker | Ubuntu 내 네이티브 dockerd (UbeROS) + Docker Desktop (remrob 등) — **서로 다른 엔진** |
| ROS | 네이티브 `/opt/ros/jazzy` + UbeROS 컨테이너(jazzy) + remrob 컨테이너(jazzy) |

## 2. ROS 도메인 배분 (가장 중요)

| 도메인 | 사용자 | 비고 |
|---|---|---|
| **42** | UbeROS 스택(rosbridge·gazebo 브리지·turtlesim), remrob-slam-lab, 물리 로봇 | Fast DDS discovery server(11811)로 격리되지만 remrob/실로봇과는 같은 도메인 |
| **77** | SLAM 실험 (`EXPERIMENT_ROS_DOMAIN_ID` 기본값) | 컨테이너 내부 기본 multicast, 스택과 격리 |

**규칙**
- SLAM 실험은 항상 77로 실행한다. 실험 스크립트가 `ROS_DISCOVERY_SERVER`와
  `FASTDDS_DEFAULT_PROFILES_FILE`을 해제하고 도메인을 바꾼다.
- **물리 로봇과 통신해야 할 때만** 실험 도메인을 로봇과 맞추고, 그 동안 UbeROS
  스택·remrob을 중지한다 (같은 도메인에 서로 다른 RMW가 섞이면 토픽 혼선).
- 서로 다른 스택을 동시에 띄우더라도 **같은 도메인에서 `/clock`, `/tf`를 이중 발행하지
  않는다** (Gazebo 2개 = clock 2개).

## 3. 자원 예산

- 상한: 8GB RAM / 4 vCPU. **Gazebo 시뮬레이터는 유휴에도 단일 코어 ~78%**(gz sim + 브리지)를 쓴다.
- 한 번에 **Gazebo 인스턴스 1개**만 실행한다:
  - UbeROS `gazebo` 서비스, 또는
  - SLAM 실험(ROS 컨테이너 내부 Harmonic), 또는
  - remrob 시뮬레이션.
- 실험 전에는 `docker compose stop gazebo`로 서비스 Gazebo를 잠시 내리는 것을 권장.
- 과거 `remrob-e2e` 컨테이너가 **exit 137**(강제 종료/OOM 계열)로 죽은 이력이 있다.
- 필요 시 `.wslconfig`를 12GB/8CPU로 올리고 `wsl --shutdown` 후 재기동.

## 4. 포트 맵

| 포트 | 노출 | 서비스 |
|---|---|---|
| 8080 | **호스트 공개** | UbeROS 단일 인그레스(proxy) — UI, `/control/`, `/experiment/`, `/gzweb/`, `/ros`, `/terminal`, `/editor` |
| 8088 | 호스트 공개 | remrob code-server (`CODE_SERVER_PORT`) |
| 6080 / 5902 / 8765 | 호스트 공개(remrob 기동 시) | noVNC / VNC / Foxglove |
| 9090, 7681, 9100, 9000, 9002, 11811 | 내부 전용 | rosbridge, ttyd, 실험 API, control, gz 웹소켓, discovery |

**규칙**: 새 서비스도 호스트에 직접 게시하지 않고 proxy의 location으로 노출한다
(INV-04 원칙). 8080 충돌 시 `UBEROS_PORT`(UbeROS)와 `CODE_SERVER_PORT`(remrob)를 함께 조정.

## 5. 인증·외부 노출

- `UBEROS_AUTH=off`가 기본값이며 **localhost 전용** 전제다. `/experiment/` API도
  proxy를 통해 같은 정책을 상속한다 (인증 없으면 LAN 누구나 실험 시작 가능).
- 비-localhost(VPN·LAN)로 노출하기 전에 반드시:
  ```bash
  htpasswd -c config/nginx/.htpasswd admin
  # After setting UBEROS_AUTH=basic in .env
  # .env 에 UBEROS_AUTH=basic 설정 후
  docker compose up -d --build proxy control
  ```
- remrob의 noVNC(6080/VNC 5902)는 자체 비밀번호를 사용하며, 공용망 노출 금지.
  외부 접속은 SSH 터널/Tailscale을 사용한다.

## 6. 결과·데이터 보존

- 실험 결과는 `experiment-results` 볼륨(`/results`)에 저장된다. 보존 개수는
  `EXPERIMENT_MAX_RESULTS`(기본 20), 총 용량은 `EXPERIMENT_MAX_RESULT_GB`(기본 10GB),
  나이는 `EXPERIMENT_MAX_RESULT_AGE_DAYS`(기본 30일)로 제한되며 오래된 실행부터 자동
  삭제된다(가장 최근 실행과 실행 중 디렉터리는 항상 보존).
- 실행 상한은 `duration + EXPERIMENT_TIMEOUT_GRACE`(기본 180초)이며 초과 시
  TERM→KILL로 회수된다.
- bag은 수백 MB까지 커질 수 있다. 분석이 끝나면 `bag_eval`로 재평가한 뒤 볼륨을 정리한다:
  `docker exec uberos-ros-1 rm -rf /results/<run_id>`
- **`~/ros2_ws`, `~/slam_datasets`는 remrob 컨테이너 사용자(GID 2000) 소유**다.
  setgid+ACL 공유 디렉터리이므로 삭제·소유권 변경 금지.
- `docker compose down -v`는 ROS 워크스페이스 볼륨까지 삭제한다. `-v` 없이 내린다.

## 7. Docker 엔진 분리

- Ubuntu 내부 dockerd: **UbeROS 스택 상시 실행** (기본 context `default`).
- Docker Desktop: remrob code-server·freshrss·cincout 등 **필요할 때만** (`desktop-linux` context).
- 두 엔진은 **이미지·볼륨·네트워크를 공유하지 않는다**.
- WSL에서 `docker`는 기본적으로 Ubuntu 엔진을 가리키고, `docker.exe`는 Windows(Docker Desktop)를 가리킨다. 대상을 혼동하지 않는다.

**유휴 시 Docker Desktop 종료 (자동 시작 해제됨)**
```powershell
# Status
docker desktop status    # 상태
# Stop when idle (stops remrob/freshrss and other containers)
docker desktop stop      # 유휴 시 종료 (remrob/freshrss 등 컨테이너 중지)
# Start when needed (restores containers with restart: unless-stopped)
docker desktop start     # 필요할 때 시작 (restart: unless-stopped 컨테이너 복구)
```
Docker Desktop의 "Start Docker Desktop when you sign in" 옵션은 꺼져 있어, 재부팅 후에는 필요할 때만 `docker desktop start`로 띄운다.
두 엔진의 WSL2 VM이 동시에 뜨면 호스트 16GB에서 메모리가 중복 사용되므로, UbeROS만 쓸 때는 Desktop을 꺼 두는 것이 원칙이다.

## 8. 버전 정책

- UbeROS `.env`: `ROS_DISTRO=jazzy`, `GZ_RELEASE=ionic`으로 고정되어 있다.
  compose 기본값은 kilted이므로 **`.env` 없이 `docker compose up` 하는 것을 금지**한다.
- gz 버전은 컨테이너별로 다르다: `gazebo` 서비스 = Ionic 9.6, ROS 컨테이너 = Harmonic 8.15.
  두 시뮬레이터를 같은 ROS 그래프/도메인에 연결하지 않는다.

## 9. 장애 대응

| 증상 | 조치 |
|---|---|
| 실험이 stop 요청 후에도 계속 실행 | API가 30초 후 SIGKILL로 회수한다. 즉시 확인: `docker exec uberos-ros-1 pgrep -af "slam_experiment\|gz sim"` |
| 실험이 시작되지 않음 (409) | 이미 실행 중이거나 워크스페이스 미빌드. `curl -s localhost:8080/experiment/api/status` 확인 후 `colcon build --symlink-install --packages-select uberos_slam_tools` |
| 패널/API 무응답 | `docker compose restart ros` (실행 중 실험은 종료됨) |
| 자원 부족/OOM | 실행 중인 시뮬레이터 중지, `docker stats`, 필요 시 `wsl --shutdown` |

## 10. 체크리스트

**실험 전**: Gazebo 인스턴스 1개 이하 · `free -h` 확인 · 도메인 77 · 결과 볼륨 여유
**외부 공개 전**: `UBEROS_AUTH=basic` · htpasswd 설정 · 8088/6080/5902 미노출 · VPN 사용
**종료 후**: 실험 프로세스 잔여 확인 · bag 정리 · `docker compose down`(=`-v` 금지)
