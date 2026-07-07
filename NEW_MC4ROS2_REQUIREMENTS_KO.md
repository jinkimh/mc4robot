# 신규 MC4ROS2 요구사항

## 1. 목적

MC4ROS2는 ROS2 시스템을 위한 로컬 정형검증 준비 워크벤치다.

시스템은 로컬 ROS2 워크스페이스를 읽고, 실행 관점에서 의미 있는
노드-토픽 그래프를 발견하며, 사용자가 RT-critical chain과 QoS 계약을
확정할 수 있게 돕는다. 이후 timing evidence와 communication evidence를
수집해 UPPAAL 또는 TChecker 같은 정형검증 도구에 넘길 Stage E 입력
패키지를 생성한다.

기존 `mc4ros2/` 구현은 참고 자료로만 사용한다. 새 시스템은 필요한 도구,
파일 포맷, 구현 경험은 재사용할 수 있지만, 제품 구조, 사용자 흐름,
데이터 모델, 실행 orchestration은 새로 설계한다.

## 2. 제품 방향

권장 제품 형태는 로컬 웹 워크벤치다.

```text
Ubuntu ROS2 machine
  local backend
    - ROS2 CLI 연동
    - ros2_tracing 실행
    - tracetools_analysis 기반 reduction
    - performance_test 기반 calibration
    - artifact/session 저장

  browser UI
    - 프로젝트 import
    - graph 및 chain 검토
    - trace 실행 제어
    - log 및 progress 표시
    - artifact viewer/editor
    - Stage E export
```

이 시스템은 클라우드 서비스가 아니다. ROS2 실행, tracing, 파일 접근은 모두
로컬 Ubuntu 머신에서 수행한다. 브라우저는 사용자 인터페이스 역할만 한다.

### 제품 핵심 thesis

MC4ROS2의 핵심 제품 가치는 trace를 실행하거나 YAML을 생성하는 데 있지 않다.
핵심은 downstream 정형검증 도구가 소비할 입력이 어떤 근거로 만들어졌고,
어떤 가정을 포함하며, 어떤 불확실성을 가진 상태인지 사용자가 검토하고 승인할
수 있게 만드는 것이다.

따라서 제품의 중심 화면과 데이터 모델은 Stage A-D의 실행 순서가 아니라 다음
세 가지 질문에 맞춰 설계되어야 한다.

1. **Readiness**: 이 세션은 Stage E에 넘겨도 되는가?
2. **Provenance**: 각 값은 어디에서 왔고 어떤 command, 파일, line, trace,
   policy에 의해 만들어졌는가?
3. **Uncertainty**: 어떤 값이 추정치이고, sample count나 coverage gap 때문에
   얼마나 믿기 어려운가?

Stage E export는 단순 zip 생성이 아니라 readiness gate를 통과한 evidence
package 발행이다.

### Pipeline stage 정의

이 문서에서 Stage A-D는 MC4ROS2가 직접 수행하는 정형검증 준비 단계다.
Stage E는 MC4ROS2가 생성한 입력 번들을 소비하는 downstream model-checking
단계이며, 첫 제품의 직접 구현 범위는 아니다. Stage F는 model-checking 결과를
다시 ROS2 개발 workflow로 되돌리는 후속 확장 단계다.

```text
ROS2 workspace
  │
  ▼
Stage A: System Discovery, Analysis Contract, And Property Definition
  │      graph.json, chains.yaml, qos_contract.yaml, verification_contract.yaml
  ▼
Stage B: Trace Evidence Collection
  │      scenario_meta.json, raw trace files, command logs
  ▼
Stage C: Empirical Timing Evidence And Analytical Bound Construction
  │      tasks.yaml, e2e.csv, timing_bounds.yaml, bounds_report.md
  ▼
Stage D: Communication Evidence Calibration
  │      arrival_model.yaml, rmw_sensitivity.md
  ▼
Readiness Gate
  │      readiness_result.json, evidence_index.json
  ▼
Stage E input bundle
         stage_e_input.zip
```

| Stage | 이름 | MC4ROS2 역할 | 주요 질문 | 주요 산출물 |
| --- | --- | --- | --- | --- |
| Stage A | System Discovery, Analysis Contract, And Property Definition | ROS2 workspace를 읽어 graph를 만들고, 사용자가 분석 대상 chain, QoS/RMW 계약, 검증 property와 assumption을 확정하게 한다. | 무엇을 검증할 것인가? 어떤 chain, deadline, QoS, executor, environment 가정을 사용할 것인가? | `graph.json`, `chains.yaml`, `qos_contract.yaml`, `verification_contract.yaml` |
| Stage B | Trace Evidence Collection | 승인된 chain을 대상으로 trace scenario를 실행하거나 기존 trace를 세션에 연결한다. | 어떤 실행 조건에서 timing evidence를 수집했는가? trace가 chain을 실제로 덮는가? | `scenario_meta.json`, raw trace files, command logs |
| Stage C | Empirical Timing Evidence And Analytical Bound Construction | trace evidence에서 empirical timing 값을 산출하고, 가능한 경우 executor/callback-group/resource model을 반영한 analytical bound를 구성한다. | 값이 관측 percentile인가, 보수적 estimate인가, 분석적 upper bound인가? executor와 callback group semantics가 반영되었는가? | `tasks.yaml`, `e2e.csv`, `timing_bounds.yaml`, `bounds_report.md` |
| Stage D | Communication Evidence Calibration | topic arrival model과 middleware/RMW/QoS calibration evidence를 분리해 생성한다. | application input arrival과 middleware latency/drop calibration을 구분했는가? Stage E에서 어떤 통신 가정을 사용할 것인가? | `arrival_model.yaml`, `rmw_sensitivity.md` |
| Readiness Gate | Stage E Readiness Validation | Stage A-D artifact가 서로 일관적이고 근거와 불확실성이 명시되었는지 검증한다. | 이 세션을 Stage E에 넘겨도 되는가? 무엇이 FAIL/WARN/ACK 상태인가? | `readiness_result.json`, `evidence_index.json` |
| Stage E | Formal Model Generation And Model Checking | MC4ROS2 밖의 downstream 단계다. Stage E는 bundle을 받아 UPPAAL/TChecker용 모델 생성과 모델체킹을 수행한다. | 준비된 evidence package로 timed model을 만들고 property를 검증할 수 있는가? | UPPAAL/TChecker model, verification result |
| Stage F | Counterexample Reproduction And Repair Loop | 첫 제품 밖의 후속 단계다. Stage E의 반례를 ROS2 실행/trace/개선 제안으로 되돌린다. | 검증 실패를 실제 ROS2 동작에서 재현하고 수정 방향을 제시할 수 있는가? | counterexample replay, patch/sidecar proposal |

Stage A-D는 순차 pipeline처럼 보이지만, 제품 경험은 단순한 stepper가 아니어야
한다. 사용자는 언제든 artifact와 readiness 상태를 보며 어떤 근거가 부족한지,
어떤 uncertainty를 승인해야 하는지, 어떤 stage를 다시 실행해야 하는지 이해할
수 있어야 한다.

## 3. 범위

### 포함

- 로컬 ROS2 워크스페이스 또는 패키지 디렉터리 import
- package, launch file, node, topic, service, callback, callback group,
  executor, QoS 설정 발견
- RT-critical chain 후보 생성 및 검토
- 분석 계약 확정: selected chains, deadline, property, assumption, QoS, RMW,
  executor model, scenario set
- `ros2_tracing` 기반 trace evidence 수집
- `tracetools_analysis` 기반 empirical timing evidence reduction 및 analytical
  bound construction
- `performance_test` 또는 호환 가능한 측정 backend 기반 통신/버스트 특성
  calibration
- artifact 간 일관성 검증 및 Stage E readiness gate
- provenance, confidence, uncertainty, user override 추적
- 세션 기반 저장 및 재개
- Stage E 입력 번들 export

### 첫 제품에서 제외

- 기존 UI를 그대로 재사용
- 클라우드 배포
- 원격 ROS2 머신 관리
- 새로운 model checker 개발
- 하드웨어 의존 시스템의 완전 자동 mocking
- 사용자 ROS2 워크스페이스 직접 수정
- Stage F 반례 재현 및 자동 수정 루프 전체 구현

Stage E 모델 생성과 Stage F 재현 루프는 이후 확장할 수 있다. 첫 제품은
Stage E 입력을 신뢰할 수 있게 만드는 데 집중한다.

## 4. 핵심 산출물

새 시스템은 명확한 artifact contract를 유지해야 한다.

| Artifact | 목적 |
| --- | --- |
| `graph.json` | 노드, 토픽, 서비스, callback, QoS, 연결 관계 |
| `chains.yaml` | 사용자가 승인한 RT-critical chain 및 deadline |
| `qos_contract.yaml` | 분석에 사용할 고정 QoS/RMW 가정 |
| `verification_contract.yaml` | Stage E에서 검증할 property, assumption, model scope |
| `scenario_meta.json` | trace scenario 실행 환경 및 메타데이터 |
| `tasks.yaml` | 정형검증용 callback/task timing model |
| `e2e.csv` | chain별 end-to-end latency 통계 |
| `timing_bounds.yaml` | empirical estimate와 analytical bound의 구분 및 근거 |
| `bounds_report.md` | timing bound 신뢰도, 위험, 권고사항 |
| `arrival_model.yaml` | topic arrival, burst, latency, throughput, drop model |
| `rmw_sensitivity.md` | RMW/QoS 민감도 리포트 |
| `readiness_result.json` | Stage E export 가능 여부, FAIL/WARN/ACK 결과 |
| `evidence_index.json` | artifact 값의 source, command, policy, confidence index |
| `pipeline_summary.md` | 전체 세션 요약 |
| `stage_e_input.zip` | downstream 정형검증 도구용 export bundle |

## 5. 기능 요구사항

### FR-001: 프로젝트 Import

시스템은 사용자가 선택한 로컬 ROS2 워크스페이스 또는 패키지 디렉터리를
분석 프로젝트로 등록해야 한다.

탐지 항목:

- `package.xml`
- `CMakeLists.txt`
- `setup.py`
- launch files
- source workspace / install workspace 구조
- ROS distro
- active RMW implementation
- 관련 environment variables

### FR-002: 정적 Discovery

시스템은 launch file과 source file을 정적으로 분석해 다음 정보를 추출해야 한다.

- nodes
- publishers
- subscribers
- services and clients
- timers
- 가능한 경우 callback symbol
- callback group 선언
- executor 선언
- message type
- QoS 선언

정적 discovery 결과에는 provenance가 포함되어야 한다. 가능하면 사용자는 특정
node, topic, QoS 가정이 어떤 파일이나 line에서 왔는지 볼 수 있어야 한다.

### FR-003: Runtime Discovery

ROS2 시스템이 실행 중인 경우, 시스템은 ROS2 CLI를 통해 runtime state를
선택적으로 조회할 수 있어야 한다.

최소 runtime query:

- `ros2 node list`
- `ros2 node info`
- `ros2 topic list -t`
- `ros2 topic info -v`
- timeout이 적용된 `ros2 topic hz`

runtime data는 static data와 병합되어야 한다. 충돌이 있으면 조용히 덮어쓰지
말고 사용자에게 명시적으로 보여야 한다.

### FR-004: Graph 생성

시스템은 static discovery와 runtime discovery 결과를 바탕으로 `graph.json`을
생성해야 한다.

graph에는 다음 정보가 포함되어야 한다.

- node identity
- package 및 executable
- namespace
- publishers
- subscribers
- services and clients
- message types
- QoS settings
- callback groups
- executor estimate
- data source provenance
- confidence level

### FR-005: Chain 후보 생성

시스템은 graph에서 RT-critical chain 후보를 제안해야 한다.

후보 탐지 우선순위:

- sensor-to-actuator path
- control-loop path
- high-rate topic
- deadline QoS가 있는 topic
- `/cmd_vel` 같은 command topic으로 끝나는 path
- 사용자가 제공한 chain hint

각 후보에는 rationale이 포함되어야 한다. 자동 제안은 초안이지 계약이 아니다.

### FR-006: Chain 승인

사용자는 chain을 승인, 수정, 생성, 삭제할 수 있어야 한다.

승인된 chain은 다음 정보를 포함해야 한다.

- chain ID
- 사람이 읽을 수 있는 이름
- 순서가 있는 nodes 및 topics
- deadline
- trigger model
- priority
- rationale

이후 분석 단계는 승인된 chain만 사용해야 한다.

### FR-007: QoS Contract

시스템은 승인된 chain에서 사용하는 모든 topic에 대해 `qos_contract.yaml`을
생성해야 한다.

contract에는 다음 정보가 포함되어야 한다.

- reliability
- durability
- history policy
- depth
- deadline
- 가능한 경우 lifespan
- RMW implementation
- 각 값의 source
- user override marker

사용자 override는 edit history와 함께 보존해야 한다.

### FR-008: Verification Contract

시스템은 Stage E에서 검증할 property와 모델링 가정을
`verification_contract.yaml`로 저장해야 한다.

contract에는 다음 정보가 포함되어야 한다.

- contract ID 및 version
- 검증 대상 chain IDs
- property type: deadline, bounded response, reachability, safety
- property expression: 예를 들어 chain end-to-end latency <= deadline
- deadline source: user input, QoS deadline, requirement document, derived
- executor model: single-threaded, multi-threaded, static single-threaded,
  unknown
- callback group semantics: mutually-exclusive, reentrant, unknown
- scheduling assumption: default executor, priority-driven extension, unknown
- communication assumption: observed arrival, calibrated middleware latency,
  conservative bound, unknown
- environment assumption: RMW, CPU/core, OS/kernel, load scenario
- out-of-scope behavior: modeled, approximated, ignored 항목
- user approval marker

자동 생성된 property와 assumption은 초안일 뿐이며, Stage E export 전 사용자가
검토하고 승인해야 한다.

### FR-009: Trace Scenario 계획

시스템은 승인된 chain에 대한 trace scenario를 정의해야 한다.

최소 scenario type:

- `normal`
- `max_load`
- `burst`

각 scenario는 다음 정보를 지정해야 한다.

- duration
- warmup
- tracepoint preset
- load generator settings
- 사용하는 경우 dummy publisher 또는 bag playback input
- RMW
- CPU/core assumptions
- expected chain coverage

### FR-010: Trace 실행

시스템은 `ros2_tracing`을 통해 trace collection을 실행해야 한다.

필수 동작:

- session start/stop 안정화
- 실행 log를 UI로 streaming
- timeout 강제
- scenario별 trace 저장
- `scenario_meta.json` 작성
- cancellation 지원
- command log 보존

부분 실패를 지원해야 한다. 하나의 scenario가 실패해도 성공한 scenario 결과는
계속 사용할 수 있어야 한다.

### FR-011: Empirical Timing Evidence Reduction

시스템은 trace data를 empirical timing evidence로 reduce해야 한다.

계산 항목:

- callback duration p50, p99, p99.9
- WCET estimate
- jitter estimate
- 관측 가능한 경우 blocking estimate
- chain별 E2E latency
- deadline margin
- sample count
- scenario source
- confidence level
- source type: observed trace, sample trace, imported trace
- uncertainty flags

출력:

- `tasks.yaml`
- `e2e.csv`

### FR-012: Analytical Timing Bound Construction

시스템은 가능한 경우 empirical timing evidence를 executor, callback group,
resource access model과 결합해 analytical timing bound를 구성해야 한다.

초기 MVP에서는 완전한 response-time analysis를 구현하지 않아도 된다. 단,
artifact는 각 timing 값이 어떤 종류인지 명확히 구분해야 한다.

bound kind:

- `observed_percentile`
- `observed_worst`
- `estimated_wcet`
- `analytical_upper_bound`
- `user_override`

분석 모델은 다음 항목을 표현할 수 있어야 한다.

- executor type
- thread count 또는 unknown marker
- callback group semantics
- chain trigger model
- deadline type: arbitrary 또는 constrained
- blocking source: callback group, executor queueing, resource/accelerator
  access, unknown
- priority 또는 scheduling assumption
- bound policy
- confidence level

출력:

- `timing_bounds.yaml`
- `bounds_report.md`

분석적으로 보장되지 않은 값은 `analytical_upper_bound`로 표시해서는 안 된다.

### FR-013: Bound Policy 관리

시스템은 timing bound 산출 정책을 명시적으로 관리하고 수정할 수 있게 해야 한다.

정책 필드:

- percentile: p99, p99.9, p99.99
- margin percentage
- outlier policy
- minimum sample count
- scenario selection policy
- heavy-tail handling

정책을 변경하면 영향을 받는 timing artifact를 재생성해야 한다. 이전 실행
이력은 보존해야 한다.

### FR-014: Communication Calibration

시스템은 chain topic에 대한 arrival 및 burst model을 생성해야 한다.

가능하면 `performance_test`를 사용하고, 이후 호환 가능한 backend를 추가할 수
있어야 한다.

생성되는 `arrival_model.yaml`에는 다음 정보가 포함되어야 한다.

- model source: observed application traffic, bag playback, synthetic load,
  performance_test calibration, user override
- nominal rate
- minimum inter-arrival time
- 가능한 경우 maximum inter-arrival time
- burst window
- window당 maximum messages
- drop condition
- latency p50, p99, p99.9, worst observed
- throughput
- RMW
- 측정에 사용한 QoS
- confidence level
- uncertainty flags

`performance_test` 결과는 middleware/RMW/QoS calibration evidence로 취급해야
한다. 실제 application topic arrival을 직접 관측한 값과 혼합해서는 안 되며,
source와 적용 범위를 명확히 표시해야 한다.

### FR-015: RMW Sensitivity

설정된 경우 시스템은 지원하는 RMW implementation을 비교해야 한다.

초기 지원 대상:

- `rmw_cyclonedds_cpp`
- `rmw_fastrtps_cpp`

출력 `rmw_sensitivity.md`는 RMW 선택이 latency, throughput, drop behavior,
Stage E 보수성에 어떤 영향을 주는지 설명해야 한다.

### FR-016: Artifact Viewer And Editor

UI는 생성된 artifact를 조회할 수 있어야 한다.

지원 artifact type:

- YAML
- JSON
- CSV
- Markdown
- logs

YAML과 JSON artifact는 제한된 편집을 지원해야 한다. 분석 계약에 영향을 주는
필드를 수정하면 user override로 표시해야 한다.

### FR-017: Stage E Readiness Check

export 전에 시스템은 세션이 Stage E에 넘길 준비가 되었는지 검증해야 한다.
Readiness check는 파일 존재 여부 확인이 아니라 artifact contract 전체의
일관성과 신뢰도를 검증하는 제품 핵심 기능이다.

필수 체크:

- 모든 chain에 deadline이 있는가
- 모든 chain callback이 `tasks.yaml`에 있는가
- 모든 chain topic이 `qos_contract.yaml`에 있는가
- 모든 approved property가 `verification_contract.yaml`에 있는가
- 모든 chain topic이 `arrival_model.yaml`에 있는가
- 모든 WCET 값이 0보다 큰가
- timing 값의 bound kind가 명확한가
- analytical upper bound가 아닌 값을 Stage E에서 bound처럼 사용하지 않는가
- artifact 사이의 RMW 가정이 일관적인가
- executor/callback group 가정이 graph, tasks, timing bounds 사이에서
  일관적인가
- sample count가 낮은 task가 경고되는가
- low-confidence estimate가 경고되는가
- manual override가 목록화되는가
- static/runtime discovery conflict가 해결 또는 승인되었는가
- trace coverage가 승인된 chain을 실제로 포함하는가
- mocked input 또는 sample trace 사용 여부가 명시되었는가
- bound policy 변경 후 stale artifact가 남아 있지 않은가
- command failure 또는 partial scenario failure가 export summary에 반영되었는가

FAIL 항목이 있으면 export를 막아야 한다. WARN 항목은 사용자가 명시적으로
확인한 경우에만 진행할 수 있다.

출력 `readiness_result.json`에는 다음 정보가 포함되어야 한다.

- overall status: `PASS`, `PASS_WITH_WARNINGS`, `FAIL`
- check ID
- severity: `FAIL`, `WARN`, `INFO`
- affected artifact
- affected chain/topic/task
- human-readable message
- machine-readable reason code
- recommended action
- user acknowledgement status
- timestamp

### FR-018: Provenance And Evidence Index

시스템은 생성되거나 편집된 모든 Stage E 관련 값에 대해 provenance를 추적해야
한다.

각 provenance record는 다음 정보를 포함해야 한다.

- artifact path
- JSON pointer 또는 YAML path
- value summary
- source type: `static_source`, `runtime_cli`, `trace`, `performance_test`,
  `user_override`, `sample_data`, `derived`
- source reference: file path/line, command, trace file, scenario ID, policy ID
- generated command 및 exit status
- tool version 또는 parser version
- confidence level
- uncertainty flags
- 생성 또는 수정 시간

`evidence_index.json`은 Stage E export bundle에 포함되어야 하며,
UI는 artifact field에서 해당 provenance record로 이동할 수 있어야 한다.

### FR-019: Uncertainty Review

시스템은 estimate와 assumption을 proof처럼 표시하지 않아야 한다. 사용자는
export 전에 불확실성 항목을 검토해야 한다.

최소 uncertainty flag:

- `low_sample_count`
- `missing_runtime_data`
- `static_runtime_conflict`
- `trace_coverage_gap`
- `mocked_input`
- `sample_trace`
- `heavy_tail_distribution`
- `estimated_blocking`
- `unknown_executor_semantics`
- `unknown_callback_group_semantics`
- `empirical_estimate_used_as_bound`
- `accelerator_dependency_unmodeled`
- `derived_qos_default`
- `manual_override`
- `partial_scenario_failure`

UI는 uncertainty flag를 chain, topic, task, artifact 단위로 집계해 보여야
한다. WARN 수준의 uncertainty는 사용자가 명시적으로 acknowledge해야 export할
수 있다.

### FR-020: Export

시스템은 `stage_e_input.zip`을 생성해야 한다.

export bundle에는 다음이 포함되어야 한다.

- `graph.json`
- `chains.yaml`
- `qos_contract.yaml`
- `verification_contract.yaml`
- `scenario_meta.json` files
- `tasks.yaml`
- `e2e.csv`
- `timing_bounds.yaml`
- `bounds_report.md`
- `arrival_model.yaml`
- `rmw_sensitivity.md`
- `pipeline_summary.md`
- readiness-check result
- evidence index
- command logs 또는 command log reference

## 6. 세션 요구사항

모든 분석은 session 안에서 실행되어야 한다.

각 session은 다음 정보를 저장해야 한다.

- session ID
- project path
- creation time
- ROS environment
- stage status
- artifacts
- readiness result history
- evidence index
- command history
- logs
- user approvals
- user overrides
- export history

backend가 재시작되어도 session을 재개할 수 있어야 한다.

## 7. 비기능 요구사항

### NFR-001: Local-First Operation

시스템은 대상 ROS2 워크스페이스를 실행할 수 있는 동일 Ubuntu 머신에서
동작해야 한다. 핵심 기능에는 cloud dependency가 없어야 한다.

### NFR-002: Safety

시스템은 source ROS2 workspace를 직접 수정하지 않아야 한다.

launch file, parameter, mocking setup, instrumentation에 대한 변경 제안은
patch 또는 generated sidecar file 형태로 제시해야 한다.

### NFR-003: Reproducibility

생성된 모든 timing 또는 arrival 값은 다음 정보까지 추적 가능해야 한다.

- input project
- scenario
- command
- 가능한 경우 tool version
- RMW
- QoS
- CPU/system metadata
- 값을 계산한 policy
- 값을 생성한 artifact version
- 사용자가 override 또는 acknowledge한 이력

### NFR-004: Uncertainty Disclosure

시스템은 estimate를 proof처럼 표시하지 않아야 한다.

UI와 artifact는 다음 상태를 명확히 표시해야 한다.

- low sample count
- missing runtime data
- trace coverage gap
- mocked input
- heavy-tail distribution
- estimated blocking
- static/runtime discovery inconsistency

불확실성은 단순 문구가 아니라 export gate에 연결되어야 한다. FAIL은 export를
막고, WARN은 사용자가 명시적으로 acknowledge해야 진행할 수 있다.

### NFR-005: Extensibility

아키텍처는 다음 항목의 교체 또는 추가를 허용해야 한다.

- tracing backend
- trace reducer
- communication measurement backend
- bound policy
- Stage E model-generation backend

### NFR-006: Compatibility

초기 target environment:

- Ubuntu 22.04 또는 24.04
- ROS2 Humble 이상
- Chromium/Chrome, Firefox, Edge
- LTTng 지원 host
- Python backend
- local browser UI

### NFR-007: Performance

목표 성능:

- 중간 규모 ROS2 workspace의 static graph generation: 30초 이내
- 100k events trace reduction: 60초 이내
- 일반 artifact view UI interaction: 2초 이내
- log streaming latency: 500ms 이내

## 8. 개발 원칙

1. 이전 UI가 아니라 artifact contract를 중심으로 새 제품을 만든다.
2. 자동화는 초안을 만든다. 계약은 사용자가 승인한다.
3. 추론된 모든 사실에 provenance를 남긴다.
4. 숨겨진 state보다 작고 확인 가능한 artifact를 선호한다.
5. 불확실성을 화면과 문서에 드러낸다.
6. 원본 ROS2 workspace는 기본적으로 read-only로 취급한다.
7. readiness check는 export 직전 부가기능이 아니라 제품의 주 화면이자 핵심
   판단 모델이다.
8. MVP는 신뢰 가능한 Stage E input bundle 생성에 집중한다.

## 9. MVP

첫 milestone은 Stage E-ready bundle을 만드는 가장 짧은 유용한 경로에
집중한다.

MVP 요구사항:

1. 로컬 ROS2 workspace import
2. static `graph.json` 생성
3. graph field 단위 provenance 기록
4. 최소 1개 chain을 사용자가 정의하거나 승인
5. `chains.yaml` 생성 및 approval 기록
6. `qos_contract.yaml` 생성 및 user override 기록
7. `verification_contract.yaml` 생성 및 property/assumption approval 기록
8. 기존 trace data 또는 sample trace data 입력
9. `tasks.yaml` 생성
10. `e2e.csv` 생성
11. `timing_bounds.yaml` 생성
12. `bounds_report.md` 생성
13. empirical estimate와 analytical bound 구분
14. uncertainty flag 집계
15. Stage E readiness check 실행
16. `readiness_result.json` 생성
17. `evidence_index.json` 생성
18. readiness gate를 통과한 경우에만 `stage_e_input.zip` export

MVP는 live trace execution, full communication calibration, RMW sensitivity
comparison을 뒤로 미룰 수 있다. 단, artifact interface는 이후 결과를 받을 수
있도록 먼저 설계되어야 한다.

MVP에서 가장 먼저 검증해야 할 사용자 경험은 "사용자가 zip을 받을 수 있는가"가
아니라 "사용자가 왜 이 zip이 Stage E에 넘겨도 되는지, 또는 왜 아직 안 되는지
이해할 수 있는가"이다.

## 10. 확정된 제품 결정

다음 항목은 첫 제품 요구사항의 기준 결정으로 본다.

1. MC4ROS2는 모델체커 자체가 아니라 Stage E 입력 번들을 준비하는 로컬
   워크벤치다.
2. 첫 제품의 핵심 가치는 trace 실행 자동화가 아니라 readiness, provenance,
   uncertainty를 통해 Stage E 입력의 신뢰 가능성을 판단하게 하는 것이다.
3. Stage A-D와 Readiness Gate는 첫 제품 범위에 포함한다.
4. Stage E model generation/model checking과 Stage F counterexample repair
   loop는 첫 제품의 직접 구현 범위에서 제외한다.
5. `verification_contract.yaml`, `timing_bounds.yaml`,
   `readiness_result.json`, `evidence_index.json`은 MVP의 핵심 artifact다.
6. empirical estimate는 analytical upper bound와 반드시 구분한다.
7. 사용자가 승인하지 않은 assumption, override, WARN uncertainty가 포함된
   bundle은 Stage E-ready로 간주하지 않는다.
8. source ROS2 workspace는 기본적으로 read-only로 다루며, 필요한 변경은
   patch 또는 sidecar artifact로 제안한다.
9. MVP는 live trace execution과 full RMW sensitivity보다 imported/sample
   trace 기반의 artifact contract, readiness gate, export flow 검증을
   우선한다.

## 11. 연구 및 상업화 가설

### 연구 가설

MC4ROS2의 연구 기여는 ROS2 시스템을 모델체커로 자동 변환하는 것이 아니라,
정형검증 입력을 만들기 전에 필요한 evidence, assumption, uncertainty를
검토 가능한 artifact contract로 구조화하는 데 있다.

주요 연구 질문:

- ROS2 formal verification 준비 과정에서 어떤 값이 관측치, 추정치, 분석적
  bound, 사용자 override인지 명확히 분리할 수 있는가?
- readiness gate가 부정확하거나 근거가 부족한 model-checking input을 export
  전에 효과적으로 차단할 수 있는가?
- provenance와 uncertainty taxonomy가 formal-methods 전문가와 ROS2 개발자
  사이의 handoff 오류를 줄일 수 있는가?

### 상업화 가설

초기 상업적 대상은 일반 ROS2 개발자가 아니라 safety-critical robotics,
autonomous systems, industrial automation, formal verification 팀이다.

초기 제품 wedge는 "ROS2 model checker"가 아니라 "ROS2 critical chain
readiness/evidence bundle generator"다. 고객은 Stage E 검증 결과 자체보다
그 검증에 들어가는 입력이 어떤 근거와 가정 위에 만들어졌는지 설명할 수 있는
패키지에 비용을 지불할 가능성이 높다.

초기 유료 가치는 다음 기능에서 나온다.

- CI readiness gate
- organization-specific assumption policy
- evidence report export
- UPPAAL/TChecker adapter
- custom RMW/QoS/executor adapter
- safety review workflow

## 12. 참고 자료

다음 문서는 기존 설계와 구현을 이해하기 위한 historical reference다.

- `mc4ros2/docs/MC4ROS2_GUI_r1.MD`
- `mc4ros2/docs/MC4ROS2_Pipeline_Design.md`
- `mc4ros2/docs/MC4ROS2_Pipeline_Requirements.md`
- `mc4ros2/docs/TOOLS_DESCRIPTION.md`

이 문서들은 새 시스템 설계에 참고할 수 있지만, 그대로 따라야 하는 binding
requirement는 아니다.
