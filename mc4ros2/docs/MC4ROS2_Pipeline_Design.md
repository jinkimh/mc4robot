# MC4ROS2 파이프라인 설계 문서
## 웹 기반 ROS2 정형검증 준비 파이프라인 (단계 A–D)

> **목적**: 로컬 ROS2 패키지를 읽어 단계 A–D를 자동 수행하고,
> 단계 E(UPPAAL/TChecker 정형 모델 생성 & 모델체킹)에 필요한
> `tasks.yaml`, `arrival_model.yaml`, `qos_contract.yaml`, executor 구조를 생성한다.

---

## 1. 시스템 개요

### 1.1 포지셔닝

```
[로컬 ROS2 워크스페이스]
        │
        ▼
┌─────────────────────────────────────┐
│         MC4ROS2 Web Dashboard       │  ← 이 시스템
│  ┌────┐  ┌────┐  ┌────┐  ┌────┐    │
│  │ A  │→ │ B  │→ │ C  │→ │ D  │    │
│  └────┘  └────┘  └────┘  └────┘    │
└───────────────────┬─────────────────┘
                    │  Stage E 입력 패키지
                    ▼
        [UPPAAL / TChecker 모델체커]
```

### 1.2 핵심 산출물 (Stage E 입력)

| 파일 | 생성 단계 | 용도 |
|------|-----------|------|
| `graph.json` | A | 노드–토픽–서비스 그래프 |
| `chains.yaml` | A | RT-critical chain 정의 |
| `qos_contract.yaml` | A | QoS 계약 고정 |
| `scenario_meta.json` | B | 트레이싱 환경 메타데이터 |
| `tasks.yaml` | C | 태스크셋: C_wc, J_wc, B_wc, trigger, group, executor |
| `e2e.csv` | C | 체인별 E2E latency 분포/상한 |
| `bounds_report.md` | C | 상한 민감도 리포트 |
| `verification_contract.yaml` | C | 모델체커가 사용할 verification property와 deadline 계약 |
| `timing_bounds.yaml` | C | WCET/E2E bound와 provenance 요약 |
| `arrival_model.yaml` | D | 토픽별 도착/버스트 모델 |
| `rmw_sensitivity.md` | D | RMW별 통신 특성 차이 |
| `readiness_result.json` | E | Stage E export 가능 여부, FAIL/WARN, acknowledgement 상태 |
| `evidence_index.json` | E | artifact field별 source/provenance/quality lookup |

---

## 2. 아키텍처

### 2.1 전체 구조

```
┌──────────────────────────────────────────────────────────────┐
│                        Browser (SPA)                         │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌────────────┐  │
│  │  Stage A │  │  Stage B │  │  Stage C │  │  Stage D   │  │
│  │  Panel   │  │  Panel   │  │  Panel   │  │  Panel     │  │
│  └──────────┘  └──────────┘  └──────────┘  └────────────┘  │
│  ┌─────────────────────────────────────────────────────────┐ │
│  │           Artifact Viewer / Export Panel                │ │
│  └─────────────────────────────────────────────────────────┘ │
└─────────────────────────┬────────────────────────────────────┘
                          │ WebSocket + REST API
┌─────────────────────────▼────────────────────────────────────┐
│                    Backend Server (Python/FastAPI)            │
│                                                              │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌────────────┐  │
│  │A-Collector│  │B-Runner  │  │C-Reducer │  │D-Planner   │  │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └─────┬──────┘  │
│       │              │              │               │         │
│  ┌────▼──────────────▼──────────────▼───────────────▼──────┐ │
│  │                 Artifact Store (로컬 파일시스템)           │ │
│  │   /workspace/{session_id}/A/ B/ C/ D/ export/           │ │
│  └──────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────┘
                          │
              ┌───────────┼───────────┐
              ▼           ▼           ▼
         ros2 CLI    LTTng/          performance_test
         ros2_tracing tracetools     (ApexAI)
```

### 2.2 컴포넌트 목록

| 컴포넌트 | 역할 | 기술 |
|----------|------|------|
| **Frontend SPA** | 파이프라인 제어 UI | React + TypeScript |
| **Backend API** | 도구 실행, 아티팩트 관리 | Python 3.11, FastAPI |
| **WebSocket Bus** | 실시간 로그/진행 스트리밍 | FastAPI WebSocket |
| **A-Collector** | ROS2 CLI 래퍼 + graph/chain/qos 생성 | Python subprocess |
| **B-Runner** | ros2_tracing 세션 실행, 시나리오 관리 | Python + LTTng API |
| **C-Reducer** | tracetools_analysis 래퍼 + 상한화 엔진 | Python + pandas |
| **D-Planner** | performance_test 실행 + arrival_model 생성 | Python subprocess |
| **Artifact Store** | 세션별 파일 저장/버전 관리 | 로컬 파일시스템 |
| **Readiness/Evidence Engine** | Stage E 입력 검증, WARN acknowledgement, evidence index 생성 | Python |
| **Export Engine** | Stage E 입력 패키지 번들링 | Python + zip |

---

## 3. 단계별 상세 설계

---

### 3.1 단계 A — 시스템 인벤토리 / 체인 고정

#### 3.1.1 목표
ROS2 런타임 또는 launch 파일을 분석하여 분석 대상(체인)과 QoS 계약을 확정한다.

#### 3.1.2 입력
| 입력 | 필수 | 설명 |
|------|------|------|
| ROS2 워크스페이스 경로 | 필수 | 로컬 `src/` 또는 install된 경로 |
| launch 파일 경로 | 선택 | `.launch.py` / `.launch.xml` |
| 실행 중인 ROS2 시스템 | 선택 | ros2 CLI로 쿼리 가능 상태 |
| 체인 힌트 (텍스트) | 선택 | 사용자가 수동으로 지정 |

#### 3.1.3 A-Collector 동작 흐름

```
[launch 파일 정적 파싱]          [런타임 ROS2 CLI 쿼리]
        │                                │
        ├─ node 목록 추출                ├─ ros2 node list
        ├─ topic 연결 추출               ├─ ros2 node info <node>
        ├─ 메시지 타입 파악               ├─ ros2 topic list -t
        └─ QoS 파라미터 추출             ├─ ros2 topic info -v <topic>
                │                        └─ ros2 topic hz <topic>  (선택)
                └──────────┬─────────────┘
                           │ 정규화/병합
                           ▼
                    [graph.json 생성]
                           │
                    [체인 후보 자동 추론]
                    ─ sensor 토픽 → 처리 노드 → actuator 토픽 패턴
                    ─ 최장/최단 경로, 구독자 수 기반 Top-K
                           │
                    [사용자 검토/확정 UI]
                           │
                    [chains.yaml 확정]
                           │
                    [QoS 파라미터 추출 → qos_contract.yaml]
```

#### 3.1.4 산출물 스펙

**graph.json**
```json
{
  "nodes": [
    {
      "id": "sensor_node",
      "package": "sensor_pkg",
      "executable": "sensor_exec",
      "namespace": "/robot",
      "publishers": ["topic_a"],
      "subscribers": ["topic_b"],
      "services": ["srv_c"],
      "callback_groups": ["MutuallyExclusive", "Reentrant"],
      "executor": "single_threaded"
    }
  ],
  "topics": [
    {
      "name": "/scan",
      "type": "sensor_msgs/msg/LaserScan",
      "publishers": ["sensor_node"],
      "subscribers": ["slam_node"],
      "qos": {
        "reliability": "RELIABLE",
        "durability": "VOLATILE",
        "depth": 10,
        "deadline_ms": 100
      }
    }
  ],
  "services": [],
  "meta": {
    "collected_at": "2024-01-01T00:00:00Z",
    "rmw": "rmw_cyclonedds_cpp",
    "ros_distro": "humble"
  }
}
```

**chains.yaml**
```yaml
chains:
  - id: chain_1
    name: "LiDAR → Planner → CMD"
    priority: critical
    deadline_ms: 100
    nodes:
      - sensor_node
      - slam_node
      - planner_node
    topics:
      - /scan
      - /map
      - /cmd_vel
    trigger:
      type: periodic
      period_ms: 50
    rationale: "자동 추론: sensor→actuator 최장경로"

  - id: chain_2
    name: "IMU → Controller"
    priority: high
    deadline_ms: 20
    nodes:
      - imu_node
      - controller_node
    topics:
      - /imu/data
      - /cmd_vel
    trigger:
      type: periodic
      period_ms: 10
    rationale: "사용자 지정"
```

**qos_contract.yaml**
```yaml
version: "1.0"
contracts:
  - topic: "/scan"
    reliability: RELIABLE
    durability: VOLATILE
    depth: 10
    deadline_ms: 100
    lifespan_ms: 200
    keep_last: true

  - topic: "/cmd_vel"
    reliability: BEST_EFFORT
    depth: 1
    deadline_ms: 20

analysis_scope:
  chains: [chain_1, chain_2]
  rmw: rmw_cyclonedds_cpp
  executor_model: single_threaded
```

#### 3.1.5 UI 요구사항
- 워크스페이스 경로 브라우저 (로컬 폴더 선택)
- 노드–토픽 그래프 인터랙티브 시각화 (D3.js / Cytoscape.js)
- 체인 후보 목록 (자동 추론 결과 + 사용자 편집)
- QoS 테이블 편집기 (인라인 수정)
- "체인 확정" 버튼 → chains.yaml / qos_contract.yaml 저장

---

### 3.2 단계 B — 타임라인 증거 수집 (ros2_tracing)

#### 3.2.1 목표
확정된 체인에 대해 정상/최대부하/버스트 시나리오에서 LTTng 트레이스를 수집한다.

#### 3.2.2 입력
| 입력 | 소스 |
|------|------|
| `chains.yaml` | Stage A 산출물 |
| `qos_contract.yaml` | Stage A 산출물 |
| 시나리오 정의 | UI에서 사용자 지정 |
| tracepoint preset | UI 선택 또는 자동 추천 |

#### 3.2.3 B-Runner 동작 흐름

```
[시나리오 매트릭스 생성]
  - normal: 정상 부하, 정상 QoS
  - max_load: CPU 80%+, 최대 메시지 레이트
  - burst: 특정 토픽에 burst 주입

[tracepoint 선택 (preset)]
  - callback_wcet: rclcpp_callback_start/end
  - executor_queue: rclcpp_executor_*
  - dds_latency: ros2:* DDS 이벤트
  - full: 위 전체

[각 시나리오 실행 절차]
  1. 부하 생성기 시작 (stress-ng / 더미 퍼블리셔)
  2. ros2 trace 세션 시작 (워밍업 대기 후)
  3. 지정 시간 수집 (기본 30초)
  4. 세션 종료 + 메타데이터 기록
  5. trace/ 파일 저장

[scenario_meta.json 생성]
  - 수집 시각, RMW, 커널, CPU 정책
  - stress 레벨, 메시지 레이트, QoS 설정
  - 트레이스 파일 경로
```

#### 3.2.4 산출물 스펙

**디렉토리 구조**
```
B/
  normal/
    trace/          ← LTTng CTF 형식
    scenario_meta.json
  max_load/
    trace/
    scenario_meta.json
  burst/
    trace/
    scenario_meta.json
```

**scenario_meta.json**
```json
{
  "scenario": "max_load",
  "collected_at": "2024-01-01T12:00:00Z",
  "duration_sec": 30,
  "warmup_sec": 5,
  "system": {
    "rmw": "rmw_cyclonedds_cpp",
    "ros_distro": "humble",
    "kernel": "6.8.0-90-generic",
    "cpu_cores": 8,
    "cpu_governor": "performance",
    "rt_kernel": false
  },
  "load_config": {
    "stress_cpu_percent": 80,
    "stress_tool": "stress-ng",
    "extra_publishers": [
      {"topic": "/scan", "rate_hz": 20, "msg_size_bytes": 4096}
    ]
  },
  "tracepoints": ["rclcpp_callback_start", "rclcpp_callback_end",
                  "rclcpp_executor_execute"],
  "trace_path": "B/max_load/trace/",
  "chains_covered": ["chain_1", "chain_2"]
}
```

#### 3.2.5 UI 요구사항
- 시나리오 구성 폼 (시나리오 이름, 부하 레벨, 수집 시간)
- tracepoint preset 선택 드롭다운
- 실행 상태 모니터 (WebSocket 실시간 로그)
- 수집된 trace 파일 목록 + 크기 표시
- 시나리오 병렬/순차 실행 선택

---

### 3.3 단계 C — 상한 추정 / 태스크셋 생성 (tracetools_analysis)

#### 3.3.1 목표
LTTng 트레이스를 분석하여 각 콜백의 실행시간·지터·블로킹 상한을 추정하고,
정형검증 입력인 `tasks.yaml`을 생성한다.

#### 3.3.2 입력
| 입력 | 소스 |
|------|------|
| `B/*/trace/` | Stage B 산출물 |
| `chains.yaml` | Stage A 산출물 |
| 상한 정책 설정 | UI 지정 (percentile, margin) |

#### 3.3.3 C-Reducer 동작 흐름

```
[tracetools_analysis 실행]
  - 콜백별 duration 분포 추출
  - executor queueing 시간 추출
  - E2E latency (체인별) 계산

[상한화 정책 적용]
  ┌──────────────────────────────────────┐
  │ C_wc = percentile(durations, 99.9)  │
  │         × (1 + margin)              │
  │                                     │
  │ J_wc = percentile(inter_arrival     │
  │         deviation, 99.9)            │
  │                                     │
  │ B_wc = max blocking observed        │
  │         (락/스핀락 이벤트 기반)      │
  └──────────────────────────────────────┘

[tail 특성 분석]
  - heavy-tail 여부 (kurtosis, Pareto fit)
  - 시나리오별 분포 변동 비교
  - outlier 감지 및 제거 여부 결정

[tasks.yaml 생성]
[e2e.csv 생성]
[bounds_report.md 생성]
```

#### 3.3.4 상한화 정책 설정

| 파라미터 | 기본값 | 설명 |
|----------|--------|------|
| `percentile` | 99.9 | 상한 추정 백분위 |
| `margin_pct` | 20 | 마진 (%) |
| `outlier_removal` | IQR 3σ | 이상치 제거 방식 |
| `min_samples` | 1000 | 최소 샘플 수 (경고) |
| `scenario_worst` | true | 시나리오 중 최악값 선택 |

#### 3.3.5 산출물 스펙

**tasks.yaml**
```yaml
version: "1.0"
executor: single_threaded
tasks:
  - id: tau_1
    name: "scan_callback"
    node: sensor_node
    callback_type: subscription
    topic: /scan
    trigger:
      type: periodic
      period_ms: 50
    wcet:
      C_wc_us: 3200          # worst-case execution time (μs)
      C_wc_percentile: 99.9
      C_wc_margin_pct: 20
      C_p50_us: 1100
      C_p99_us: 2400
    jitter:
      J_wc_us: 800           # worst-case jitter (μs)
      source: inter_arrival_deviation
    blocking:
      B_wc_us: 200           # worst-case blocking (μs)
      source: lock_contention_estimate
    callback_group: MutuallyExclusive
    priority: 80             # RT 우선순위 (설정된 경우)
    chain_ids: [chain_1]
    scenario_source: max_load
    confidence: high         # high/medium/low (샘플 수/변동성 기반)

  - id: tau_2
    name: "imu_callback"
    node: imu_node
    callback_type: subscription
    topic: /imu/data
    trigger:
      type: periodic
      period_ms: 10
    wcet:
      C_wc_us: 450
      C_wc_percentile: 99.9
      C_wc_margin_pct: 20
      C_p50_us: 180
      C_p99_us: 390
    jitter:
      J_wc_us: 150
      source: inter_arrival_deviation
    blocking:
      B_wc_us: 50
      source: estimate
    callback_group: MutuallyExclusive
    chain_ids: [chain_2]
    scenario_source: max_load
    confidence: high

chains_e2e:
  - chain_id: chain_1
    deadline_ms: 100
    E2E_wc_ms: 78.4
    E2E_p99_ms: 61.2
    E2E_p50_ms: 24.3
    margin_remaining_ms: 21.6
    status: SAFE            # SAFE / MARGINAL / VIOLATED

  - chain_id: chain_2
    deadline_ms: 20
    E2E_wc_ms: 18.1
    E2E_p99_ms: 14.5
    E2E_p50_ms: 5.2
    margin_remaining_ms: 1.9
    status: MARGINAL
```

**e2e.csv 형식**
```
chain_id,scenario,p50_ms,p99_ms,p99_9_ms,wc_ms,deadline_ms,status
chain_1,normal,18.2,45.3,61.2,72.1,100,SAFE
chain_1,max_load,24.3,61.2,74.8,78.4,100,SAFE
chain_1,burst,31.4,78.2,89.1,96.3,100,MARGINAL
chain_2,normal,3.1,9.2,12.1,14.3,20,SAFE
chain_2,max_load,5.2,14.5,16.8,18.1,20,MARGINAL
chain_2,burst,8.1,17.2,19.1,21.4,20,VIOLATED
```

**bounds_report.md 핵심 섹션**
```markdown
## 상한 민감도 리포트

### 위험 콜백
| 콜백 | C_wc | 변동계수(CV) | tail 특성 | 권고 |
|------|------|-------------|-----------|------|
| planner_callback | 12.4ms | 0.42 | heavy-tail | percentile 99.99 사용 권고 |

### 체인별 마진
| 체인 | deadline | E2E_wc | 마진 | 상태 |
|------|----------|--------|------|------|
| chain_2 | 20ms | 18.1ms | 9.5% | ⚠️ MARGINAL |

### 권고사항
- chain_2: 마진이 10% 미만. burst 시나리오에서 deadline 위반 관측.
  → Stage E 모델체킹에서 반드시 검증 필요
- planner_callback: heavy-tail 분포. 99.99 percentile 적용 권고.
```

#### 3.3.6 UI 요구사항
- 콜백별 duration 분포 히스토그램 (인터랙티브)
- 상한 정책 파라미터 편집 폼
- E2E latency CDF 차트 (시나리오별 오버레이)
- tasks.yaml 미리보기 + 수동 편집
- 민감도 경고 배지 (MARGINAL / VIOLATED)

---

### 3.4 단계 D — 통신/버스트 캘리브레이션 (performance_test)

#### 3.4.1 목표
QoS/RMW 조합별 통신 특성을 체계적으로 측정하여,
정형모델의 도착 곡선 파라미터(T_min, burst b, drop 조건)를 산출한다.

#### 3.4.2 입력
| 입력 | 소스 |
|------|------|
| `qos_contract.yaml` | Stage A 산출물 |
| `chains.yaml` | Stage A 산출물 |
| QoS sweep 파라미터 | UI 지정 |
| RMW 목록 | UI 선택 |

#### 3.4.3 D-Planner 동작 흐름

```
[테스트 매트릭스 자동 생성]
  체인의 각 토픽에 대해:
  ┌───────────────────────────────────────┐
  │ msg_size × rate × qos_depth × rmw    │
  │ → N개 테스트 조합                     │
  └───────────────────────────────────────┘

[performance_test 실행]
  각 조합에 대해:
  1. publisher + subscriber 노드 실행
  2. 지정 시간 측정 (기본 60초)
  3. latency/throughput/loss 수집
  4. 결과 CSV 저장

[버스트 측정]
  T_min 측정: 최소 inter-arrival 시간
  burst (Δt, b): Δt 시간 내 최대 수신 메시지 수
  drop 조건: depth 초과 시 drop 시작 rate

[arrival_model.yaml 생성]
[rmw_sensitivity.md 생성]
```

#### 3.4.4 QoS Sweep 매트릭스 설정

```yaml
# UI에서 생성되는 sweep_plan.yaml
sweep:
  topics:
    - name: /scan
      msg_type: sensor_msgs/msg/LaserScan
      msg_sizes_bytes: [1024, 4096, 16384]
      rates_hz: [10, 20, 40]
  qos_variants:
    depth: [1, 5, 10, 20]
    reliability: [RELIABLE, BEST_EFFORT]
  rmw_list:
    - rmw_cyclonedds_cpp
    - rmw_fastrtps_cpp
  duration_sec: 60
  warmup_sec: 5
```

#### 3.4.5 산출물 스펙

**arrival_model.yaml**
```yaml
version: "1.0"
topics:
  - name: /scan
    type: sensor_msgs/msg/LaserScan
    publisher_node: sensor_node
    rmw: rmw_cyclonedds_cpp
    qos:
      reliability: RELIABLE
      depth: 10

    arrival:
      nominal_rate_hz: 20
      T_min_us: 45000          # 최소 inter-arrival 시간 (μs)
      T_max_us: 55000          # 최대 inter-arrival 시간 (μs)

    burst:
      window_ms: 100           # Δt
      max_messages: 3          # Δt 내 최대 b개 도착
      model: "leaky_bucket"   # leaky_bucket / token_bucket

    drop:
      condition: "queue_full"  # queue depth 초과 시
      max_depth: 10
      drop_rate_at_2x_load: 0.02  # 2배 부하 시 drop 확률

    latency_us:
      p50: 820
      p99: 2100
      p99_9: 4300
      worst_case: 8200

    throughput:
      max_mbps: 45.2
      sustainable_mbps: 38.1

  - name: /imu/data
    type: sensor_msgs/msg/Imu
    arrival:
      nominal_rate_hz: 100
      T_min_us: 9500
      T_max_us: 10800
    burst:
      window_ms: 50
      max_messages: 6
    drop:
      condition: "queue_full"
      max_depth: 1
      drop_rate_at_2x_load: 0.15
```

**rmw_sensitivity.md 핵심 내용**
```markdown
## RMW 민감도 분석

### /scan 토픽 (4096 bytes, 20Hz)

| RMW | p99 latency | worst-case | T_min | drop@2x |
|-----|-------------|------------|-------|---------|
| CycloneDDS | 2.1ms | 8.2ms | 45ms | 2% |
| FastRTPS | 3.8ms | 15.4ms | 43ms | 8% |

**권고**: chain_1에는 CycloneDDS 사용. FastRTPS 사용 시 C_wc 15% 증가 필요.

### 정형모델 보수성 결정
- CycloneDDS 기준으로 모델 생성
- FastRTPS 대비 20% 여유 확보된 상태
- 다른 RMW 사용 시 arrival_model.yaml 재생성 필요
```

#### 3.4.6 UI 요구사항
- QoS sweep 매트릭스 편집기 (체크박스 + 슬라이더)
- 실행 진행률 (N개 조합 중 M번째)
- 결과 비교 테이블 (RMW × QoS × 지표)
- latency 분포 비교 박스플롯
- arrival_model.yaml 미리보기

---

## 4. Stage E 입력 패키지 생성

### 4.1 Export 번들 구조

```
stage_e_input_{session_id}/
├── tasks.yaml              ← C 산출물 (핵심)
├── timing_bounds.yaml      ← C 산출물 (핵심)
├── verification_contract.yaml ← C 산출물 (핵심)
├── arrival_model.yaml      ← D 산출물 (핵심)
├── qos_contract.yaml       ← A 산출물 (핵심)
├── graph.json              ← A 산출물
├── chains.yaml             ← A 산출물
├── e2e.csv                 ← C 산출물
├── bounds_report.md        ← C 산출물
├── rmw_sensitivity.md      ← D 산출물
├── scenario_meta/          ← B 산출물
│   ├── normal.json
│   ├── max_load.json
│   └── burst.json
├── readiness_result.json   ← export gate 결과와 WARN acknowledgement
├── evidence_index.json     ← artifact field별 provenance lookup
└── pipeline_summary.md     ← 자동 생성 요약
```

### 4.2 Pipeline Summary 자동 생성

```markdown
# MC4ROS2 파이프라인 실행 요약

## 분석 세션
- 세션 ID: abc123
- 실행 일시: 2024-01-01 12:00:00
- 워크스페이스: /path/to/ws

## Stage A: 시스템 인벤토리
- 노드: 8개 발견
- 토픽: 15개 발견
- 확정 체인: 2개 (chain_1, chain_2)
- QoS 계약: 6개 토픽

## Stage B: 트레이싱
- 시나리오: normal, max_load, burst (3개)
- 수집 시간: 각 30초
- tracepoint: callback_wcet + executor_queue

## Stage C: 상한 추정
- 분석 콜백: 12개
- tasks.yaml: 12개 태스크
- ⚠️ MARGINAL: chain_2 (마진 9.5%)
- ❌ VIOLATED: chain_2/burst 시나리오

## Stage D: 통신 캘리브레이션
- 테스트 조합: 48개 (2 RMW × 4 depth × 3 size × 2 rate)
- 권고 RMW: CycloneDDS
- arrival_model.yaml: 6개 토픽

## Stage E 준비 상태
| 항목 | 상태 |
|------|------|
| tasks.yaml | ✅ 완료 |
| arrival_model.yaml | ✅ 완료 |
| qos_contract.yaml | ✅ 완료 |
| executor 구조 | ✅ single_threaded |
| **검증 권고** | chain_2 deadline 위험 — 반드시 모델체킹 수행 |
```

### 4.3 Stage E 호환성 체크리스트

Export 전 자동 검증:

| 검사 항목 | 조건 |
|-----------|------|
| tasks.yaml 완전성 | 모든 체인 콜백이 포함되었는가 |
| C_wc > 0 | 모든 태스크의 C_wc가 양수인가 |
| T_min 일관성 | arrival T_min이 trigger period와 충돌하지 않는가 |
| QoS–도착 모델 매칭 | arrival_model의 토픽이 qos_contract에 존재하는가 |
| deadline 정의 | 모든 체인에 deadline_ms가 지정되었는가 |
| 샘플 수 경고 | 최소 샘플 수 미달 태스크 경고 |
| evidence provenance | sample/synthetic/seed/manual override evidence가 명시되었는가 |
| RMW 일관성 | `arrival_model.yaml`과 `rmw_sensitivity.md`의 RMW가 충돌하지 않는가 |
| WARN acknowledgement | export 전에 사용자가 WARN risk를 승인했는가 |

---

## 5. 웹 UI 설계

### 5.1 레이아웃

```
┌──────────────────────────────────────────────────────────────┐
│  MC4ROS2 Pipeline Dashboard                    [세션: abc123] │
├────────┬─────────────────────────────────────────────────────┤
│        │  ┌───────────────────────────────────────────────┐  │
│ [A]    │  │                  메인 패널                     │  │
│ Inv.   │  │                                               │  │
│ ──── ✅ │  │  (단계별 내용 표시)                           │  │
│ [B]    │  │                                               │  │
│ Trace  │  │                                               │  │
│ ──── ✅ │  └───────────────────────────────────────────────┘  │
│ [C]    │  ┌───────────────────────────────────────────────┐  │
│ Bounds │  │              실시간 로그 패널                  │  │
│ ──── 🔄 │  │  [2024-01-01 12:00:01] ros2 node list ...    │  │
│ [D]    │  │  [2024-01-01 12:00:02] 발견된 노드: 8개       │  │
│ Calib. │  └───────────────────────────────────────────────┘  │
│ ──── ⏳ │                                                      │
│        │  ┌─────────────────┐  ┌───────────────────────────┐ │
│ [Export│  │  Stage E 준비도  │  │  [Export Stage E Bundle]  │ │
│  →E]   │  │  ████████░░ 80% │  └───────────────────────────┘ │
└────────┴─────────────────────────────────────────────────────┘
```

### 5.2 단계별 패널 구성

#### A 패널
- 워크스페이스 경로 입력 + [스캔] 버튼
- 노드–토픽 그래프 (인터랙티브, D3.js)
- 체인 후보 카드 (자동 추론 결과, 수정 가능)
- QoS 테이블 편집기
- [A 완료 → B로] 버튼

#### B 패널
- 시나리오 구성 폼 (이름, 부하, 시간)
- tracepoint preset 선택
- [실행] → WebSocket 실시간 로그
- 시나리오별 수집 상태 뱃지

#### C 패널
- 상한 정책 파라미터 (percentile, margin)
- 콜백 분포 히스토그램 (클릭으로 상세)
- E2E CDF 차트
- tasks.yaml YAML 뷰어 (수동 편집 가능)
- 민감도 경고 패널

#### D 패널
- QoS sweep 매트릭스 설정
- 진행률 바 (N/Total 조합)
- RMW 비교 테이블
- arrival_model.yaml 뷰어

### 5.3 실시간 실행 상태

WebSocket으로 다음 이벤트 스트리밍:
```json
{"type": "log", "level": "info", "msg": "ros2 node list 실행 중..."}
{"type": "progress", "stage": "A", "pct": 45}
{"type": "artifact", "name": "graph.json", "path": "/session/A/graph.json"}
{"type": "warning", "msg": "chain_2: 마진 9.5% — MARGINAL"}
{"type": "stage_complete", "stage": "C"}
```

---

## 6. API 설계

### 6.1 REST API

```
POST /api/session                    → 새 세션 생성
GET  /api/session/{id}               → 세션 상태 조회

# Stage A
POST /api/session/{id}/stage-a/scan  → 워크스페이스 스캔 실행
GET  /api/session/{id}/artifacts/graph.json
PUT  /api/session/{id}/artifacts/chains.yaml   → 수정본 저장
PUT  /api/session/{id}/artifacts/qos_contract.yaml

# Stage B
POST /api/session/{id}/stage-b/run   → 시나리오 트레이싱 실행
GET  /api/session/{id}/stage-b/status

# Stage C
POST /api/session/{id}/stage-c/run   → 분석 실행
GET  /api/session/{id}/artifacts/tasks.yaml
PUT  /api/session/{id}/artifacts/tasks.yaml    → 수동 수정

# Stage D
POST /api/session/{id}/stage-d/run   → calibration 실행
GET  /api/session/{id}/artifacts/arrival_model.yaml

# Export
POST /api/session/{id}/export        → Stage E 번들 생성
GET  /api/session/{id}/export/download → ZIP 다운로드
GET  /api/session/{id}/export/checklist → legacy 호환성 검사 결과
GET  /api/session/{id}/export/readiness → readiness gate 결과
POST /api/session/{id}/export/acknowledge → WARN acknowledgement 저장
POST /api/session/{id}/export/demo-seed → MVP demo seed artifacts 생성
```

### 6.2 WebSocket

```
WS /ws/session/{id}/logs  → 실시간 실행 로그
WS /ws/session/{id}/progress → 진행률 이벤트
```

---

## 7. 기술 스택

| 계층 | 선택 | 이유 |
|------|------|------|
| Frontend | React 18 + TypeScript | SPA, 타입 안전 |
| 그래프 시각화 | Cytoscape.js | 대규모 ROS2 그래프 처리 |
| 차트 | Recharts / Plotly.js | 분포 히스토그램, CDF |
| YAML 편집기 | Monaco Editor | 인라인 YAML 편집 |
| Backend | Python 3.11 + FastAPI | async, ROS2 환경 친화 |
| WebSocket | FastAPI WebSocket | 실시간 로그 스트리밍 |
| 데이터 분석 | pandas + scipy | 분포 분석, 상한화 |
| ROS2 래퍼 | rclpy + subprocess | CLI + Python API |
| 저장소 | 로컬 파일시스템 | ROS2와 동일 머신 |

---

## 8. 배포 구조

```
mc4ros2-web/
├── frontend/              # React SPA
│   ├── src/
│   │   ├── stages/        # A, B, C, D 패널 컴포넌트
│   │   ├── components/    # 공통 UI
│   │   └── api/           # REST/WS 클라이언트
│   └── package.json
│
├── backend/               # FastAPI 서버
│   ├── app/
│   │   ├── stages/        # A, B, C, D 실행 모듈
│   │   │   ├── a_collector.py
│   │   │   ├── b_runner.py
│   │   │   ├── c_reducer.py
│   │   │   └── d_planner.py
│   │   ├── artifacts/     # 아티팩트 스토어
│   │   ├── export/        # Stage E 번들 생성
│   │   └── main.py
│   └── requirements.txt
│
└── docker-compose.yml     # 개발 환경 (선택)
```

---

## 9. 구현 우선순위

| 우선순위 | 항목 | 이유 |
|----------|------|------|
| P0 | A-Collector (graph.json, chains.yaml) | 모든 단계의 기반 |
| P0 | C-Reducer (tasks.yaml) | Stage E 핵심 입력 |
| P0 | D-Planner (arrival_model.yaml) | Stage E 핵심 입력 |
| P1 | B-Runner (트레이싱 자동화) | C의 입력 품질 결정 |
| P1 | Export + 호환성 체크 | Stage E 인터페이스 |
| P2 | 그래프 시각화 | 사용성 향상 |
| P2 | 상한 민감도 분석 UI | 의사결정 지원 |
| P3 | RMW 비교 대시보드 | 상세 분석 |

---

## 10. 주요 제약 및 가드레일

| 제약 | 대응 |
|------|------|
| 하드웨어 센서 필요 패키지 | 더미 퍼블리셔 / bag replay로 대체 |
| tracing 오버헤드 왜곡 | 짧은 세션 + 반복 + 오버헤드 비교 자동 포함 |
| 상한 신뢰도 | 샘플 수 부족 시 경고 + confidence 레벨 표시 |
| 시스템 수정 안전성 | 모든 변경은 diff 형태, 사용자 승인 후 적용 |
| Stage E 상태 폭발 | chain 중심 + QoS 계약 고정 강제 |
