# MC4ROS2 Web 백엔드/프론트엔드 사용 매뉴얼

이 문서는 `mc4ros2-web`의 로컬 실행, GUI 사용, Stage B 실측(Tracing)까지 한 번에 다룹니다.

## 1. 구성

- 백엔드: FastAPI (`mc4ros2-web/backend`)
- 프론트엔드: Vite + React (`mc4ros2-web/frontend`)
- 기본 포트:
  - Backend: `8000`
  - Frontend: `5173`

## 2. 사전 준비

### 2.1 필수

- Ubuntu + ROS 2 Humble
- Python 3.10+
- Node.js 20+
- npm

### 2.2 Stage B 실측 모드 필수(권장 자동 설치)

프로젝트 루트에서:

```bash
PROJECT_ROOT=/home/jin/prj_ws/mc4robot/mc4ros2
cd "$PROJECT_ROOT"
./scripts/enable_all_tools.sh --install-system
```

이 스크립트는 다음을 처리합니다.
- 백엔드 venv 생성/패키지 설치
- tools 하위 Python 패키지 editable 설치
- 시스템 패키지 설치(옵션): `lttng-tools`, `babeltrace2`, `python3-bt2` 등

## 3. 실행(로컬 개발 모드)

### 3.1 백엔드 실행

터미널 1:

```bash
PROJECT_ROOT=/home/jin/prj_ws/mc4robot/mc4ros2
cd "$PROJECT_ROOT/mc4ros2-web/backend"
source .venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

헬스체크:

```bash
curl http://127.0.0.1:8000/api/health
```

### 3.2 프론트엔드 실행

터미널 2:

```bash
PROJECT_ROOT=/home/jin/prj_ws/mc4robot/mc4ros2
cd "$PROJECT_ROOT/mc4ros2-web/frontend"
npm install
npm run dev -- --host 0.0.0.0 --port 5173
```

접속:

- `http://127.0.0.1:5173`

## 4. GUI 기본 사용 순서

### 4.1 Stage A (인벤토리)

1. 분석 대상 폴더 업로드 또는 경로 입력
2. `워크스페이스 스캔` 실행
3. 완료 후 `graph.json`, `chains.yaml` 생성

주의:
- Stage A가 `pending`이면 `graph.json/chains.yaml` 조회 404는 정상입니다.

### 4.2 Stage B (LTTng 트레이싱)

탭 구성:
- `환경 준비/타깃 실행`
- `트레이싱 실행/결과`
- `실행 아키텍처 오버레이`

#### (A) 실행 컨텍스트 준비

`새 컨텍스트 생성`에서 입력:

- `ROS setup`: `/opt/ros/humble/setup.bash`
- `overlay setup`: `/home/jin/prj_ws/mc4robot/mc4ros2/.tracing_overlay/ros2_tracing_humble/install/setup.bash`
- `ROS_DOMAIN_ID`: 타깃과 동일 값 (예: `90`)
- `extra setups`: 필요 시 줄바꿈으로 추가
  - `/home/jin/ros2_prj/sim_ws/install/setup.bash`
  - `/home/jin/ros2_prj/rl_f1tenth/install/setup.bash`

생성 후 `Preflight 검사`를 실행하고 상태가 `ready`인지 확인합니다.

#### (B) 타깃 실행 (선택)

`Run Profile / Embedded Terminal`에서 타깃 스크립트를 실행하거나, 외부 터미널에서 직접 실행할 수 있습니다.

예시:

```bash
cd /home/jin/ros2_prj/rl_f1tenth
./run_retrain_v2_legacy80_sim.sh \
  --checkpoint-dir checkpoints/lookahead/highspeed_s2_ld21/best \
  --max-speed 6.6 \
  --recovery-track-error 1.2 \
  --recovery-speed-max 2.2 \
  --ld-boost-min-preview-time 0.0 \
  --use-rviz true
```

#### (C) 트레이싱 실행

`트레이싱 실행/결과` 탭에서:
- 시나리오 추가/편집
- 프리셋 선택 (`Callback WCET`, `Executor Queue`, `DDS Latency`)
- `트레이싱 시작`

#### (D) 오버레이 확인

`실행 아키텍처 오버레이` 탭에서:
- 프리셋별 오버레이 보기
- 시나리오 선택
- 노드/토픽/체인 상태와 Stage B 지표 확인

### 4.3 Stage C/D/E

- Stage C: 콜백 분포 기반 `tasks.yaml` 생성
- Stage D: arrival model 캘리브레이션
- Export(E): 결과 번들 출력

## 5. 실측 모드와 synthetic 모드

- 실측 모드: 실제 ros2/lttng/babeltrace2 이벤트 기반
- synthetic 모드: 실측 도구/환경 미충족 시 제한된 결과

권장:
- Stage B는 `Preflight=ready`
- 타깃 노드 실행과 백엔드 컨텍스트가 같은 `ROS_DOMAIN_ID`

## 6. Demo Seed와 Real Evidence의 차이

`Load Demo Seed`는 MVP 화면과 ZIP 생성 흐름을 빠르게 확인하기 위한 기능입니다. 이 결과는 Stage B/C/D를 실제 ROS2 tracing/performance_test로 실행한 산출물이 아니므로 논문용 또는 최종 검증용 실측 evidence(Real Evidence)로 취급하면 안 됩니다.

실측 evidence 모드로 전환하려면 목적에 맞는 setup variant를 선택합니다. `--install-system`은 system package와 backend Python tool을 설치하고, `--build-tracing-overlay`는 tracing-enabled overlay를 빌드하며, `--build-perf-test`는 Stage D용 real `performance_test`를 빌드합니다. `--install-system`은 `sudo`/`apt`를 통한 host-level package installation을 수행할 수 있습니다.

```bash
cd /home/jin/prj_ws/mc4robot/mc4ros2
./scripts/enable_all_tools.sh --install-system --build-tracing-overlay --build-perf-test
cd mc4ros2-web/backend
./.venv/bin/python -c "import tracetools_analysis; import performance_report"
lttng --version
babeltrace2 --version
source /opt/ros/humble/setup.bash
source /home/jin/prj_ws/mc4robot/mc4ros2/.tracing_overlay/ros2_tracing_humble/install/setup.bash
ros2 run tracetools status
```

Stage B preflight는 execution context의 overlay setup을 사용하므로, 수동 terminal 확인 결과와 GUI preflight 결과가 다르면 GUI preflight 결과를 기준으로 판단합니다.

기대 상태:

- `tracetools_analysis` import 성공
- `performance_report` import 성공
- `lttng --version` 성공
- `babeltrace2 --version` 성공
- tracing 상태가 enabled 또는 Stage B 실행 시 자동 활성화 가능 상태

## 7. 자주 발생하는 문제와 해결

### 7.1 `npm enoent ... package.json`

원인: 프론트 폴더가 아닌 곳에서 `npm run dev` 실행.

해결:

```bash
PROJECT_ROOT=/home/jin/prj_ws/mc4robot/mc4ros2
cd "$PROJECT_ROOT/mc4ros2-web/frontend"
npm run dev -- --host 0.0.0.0 --port 5173
```

### 7.2 `Address already in use` (8000/5173)

```bash
ss -ltnp | rg ":(8000|5173)\\b"
pkill -f "uvicorn app.main:app" || true
pkill -f "vite --host 0.0.0.0 --port 5173" || true
```

### 7.3 Vite `ENOSPC: System limit for number of file watchers reached`

```bash
echo fs.inotify.max_user_watches=524288 | sudo tee -a /etc/sysctl.conf
echo fs.inotify.max_user_instances=1024 | sudo tee -a /etc/sysctl.conf
sudo sysctl -p
```

### 7.4 `Stage B preflight failed: Tracing disabled`

- `overlay setup` 경로 확인
- source 순서 확인: ROS setup -> extra setup들 -> tracing overlay
- 검증:

```bash
ros2 run tracetools status
lttng list -u
```

### 7.5 `Callback WCET 샘플 0`

주요 원인:
- 콜백 이벤트가 없는 프리셋(`executor_queue`, `dds_latency`) 사용
- tracing-enabled 환경/도메인 불일치
- 타깃 노드 미실행

### 7.6 Stage A 아티팩트 404 (`graph.json`, `chains.yaml`)

- Stage A 스캔 완료 전이면 정상
- Stage A 완료 후 재조회

## 8. 운영 팁

### 8.1 백엔드/프론트 재시작

```bash
# backend
PROJECT_ROOT=/home/jin/prj_ws/mc4robot/mc4ros2
cd "$PROJECT_ROOT/mc4ros2-web/backend"
source .venv/bin/activate
uvicorn app.main:app --host 0.0.0.0 --port 8000

# frontend
cd "$PROJECT_ROOT/mc4ros2-web/frontend"
npm run dev -- --host 0.0.0.0 --port 5173
```

### 8.2 세션 데이터 위치

- 기본: `~/.mc4ros2/sessions`
- 컨텍스트: `~/.mc4ros2/contexts`

세션이 너무 커지면 오래된 세션 정리 권장.

## 9. Docker 실행(선택)

`mc4ros2-web/DEPLOY_DOCKER.md` 참고.

주의:
- Docker 기본 구성은 Stage B/C/D 실측 런타임까지 완전 포함하지 않을 수 있습니다.
- 실측 중심 사용은 로컬(native) 실행을 권장합니다.

---

문의/개선 포인트가 생기면 이 문서에 환경별 실행 예시(도메인/오버레이/런치 커맨드)를 계속 추가하세요.

## Stage E Readiness Gate

Stage E export는 단순 ZIP 생성이 아니라 evidence package 발행 단계입니다.
Export 화면은 `readiness_result.json`과 `evidence_index.json`을 생성하고 다음 상태를 표시합니다.

- `PASS`: export 가능한 상태입니다.
- `PASS_WITH_WARNINGS`: FAIL은 없지만 사용자가 확인해야 할 uncertainty가 있습니다.
- `FAIL`: Stage E 입력으로 사용할 수 없어 export가 차단됩니다.

WARN 항목은 sample trace, 낮은 sample count, unknown executor semantics, manual override 같은 불확실성을 의미합니다.
사용자가 WARN을 acknowledge하면 그 사실은 `readiness_result.json`에 기록되고 export bundle에 포함됩니다.
FAIL 항목은 artifact 누락, chain deadline 누락, QoS/arrival/property 누락, 0 이하 WCET, RMW 충돌, empirical 값을 analytical upper bound로 잘못 표시한 경우처럼 bundle 신뢰성을 깨는 상태입니다.
