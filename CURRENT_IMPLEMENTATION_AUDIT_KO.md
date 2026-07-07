# 현재 MC4ROS2 구현 감사

기준 문서: `NEW_MC4ROS2_REQUIREMENTS_KO.md`  
대상 구현: `mc4ros2/`  
작성 목적: 기존 구현을 새 요구사항에 그대로 이어갈 수 있는지 판단하고, 재사용 가능한 부분과 재설계가 필요한 부분을 분리한다.

## 1. 결론

현재 `mc4ros2/mc4ros2-web` 구현은 A-D 단계의 웹 파이프라인 뼈대와 도구 연동 경험을 갖고 있지만, 새 요구사항이 요구하는 "신뢰 가능한 Stage E 입력 계약 생성기"로 보기에는 핵심 데이터 모델이 맞지 않는다.

가장 큰 문제는 자동 추론 결과, 추정값, fallback 값이 Stage E 입력 artifact에 너무 쉽게 들어간다는 점이다. 정형검증 준비 도구에서는 값 자체보다 "이 값이 어디서 왔고, 누가 승인했고, 얼마나 믿을 수 있는가"가 중요하다. 현재 구현은 이 provenance, approval, confidence, override history가 약하다.

따라서 권장 방향은 다음과 같다.

1. 기존 구현은 reference implementation으로 둔다.
2. 새 시스템은 session audit model, artifact contract, approval workflow부터 다시 설계한다.
3. 기존 코드에서는 도구 호출 방식, 일부 parser, WebSocket log streaming, UI component 아이디어만 선택적으로 재사용한다.

## 2. 요구사항 대비 핵심 문제

### P1. 자동 생성물이 바로 계약 artifact가 된다

관련 요구사항:

- FR-005: Chain 후보 생성
- FR-006: Chain 승인
- 개발 원칙 2: 자동화는 초안을 만든다. 계약은 사용자가 승인한다.

현재 구현:

- `mc4ros2-web/backend/app/stages/a_collector.py`의 `run_stage_a()`는 자동 추론 chain Top-3를 바로 `chains.yaml`로 저장한다.
- 같은 흐름에서 `chains.yaml`을 기준으로 `qos_contract.yaml`까지 생성한다.
- UI에서 사용자가 나중에 수정할 수는 있지만, Stage A 완료 시점에는 이미 자동 후보가 계약 파일처럼 존재한다.

문제:

자동 후보와 승인된 계약이 분리되지 않는다. 사용자가 승인하기 전에 Stage B/C/D가 자동 후보를 기준으로 진행될 수 있다. 이 경우 이후 trace, timing bound, arrival model 전체가 잘못된 chain을 기준으로 생성될 수 있다.

권장:

- `chain_candidates.json`과 `chains.yaml`을 분리한다.
- `chains.yaml`은 명시적 approve action 이후에만 생성한다.
- chain별 상태를 `candidate | approved | rejected | needs_review`로 관리한다.
- approval record에 사용자, 시각, 변경 diff, rationale을 남긴다.

### P2. graph provenance와 confidence가 없다

관련 요구사항:

- FR-002: 정적 Discovery
- FR-003: Runtime Discovery
- FR-004: Graph 생성
- NFR-003: Reproducibility
- NFR-004: Uncertainty Disclosure

현재 구현:

- `NodeInfo`, `TopicInfo`, `QosSettings` 모델에는 provenance, source, confidence, conflict field가 없다.
- Stage A 내부 parser는 일부 파일/라인 정보를 callback dict에 담지만 최종 `graph.json` 구조로 충분히 전달되지 않는다.
- runtime data와 static data 병합 시 충돌 정보가 별도 구조로 남지 않는다.

문제:

사용자는 다음 질문에 답할 수 없다.

- 이 topic은 launch에서 발견됐는가, source scan에서 발견됐는가, runtime query에서 발견됐는가?
- QoS depth 10은 실제 runtime 값인가, default인가?
- executor 정보는 코드에서 발견됐는가, runtime에서 발견됐는가, 기본값인가?
- static data와 runtime data가 충돌했는가?

정형검증 준비 도구에서는 이 정보가 artifact의 신뢰도를 결정한다. provenance가 없으면 Stage E 입력이 "증거 기반 계약"이 아니라 "그럴듯한 JSON"이 된다.

권장:

- 모든 node/topic/service/callback/QoS record에 `sources[]`를 둔다.
- source record에는 `kind`, `path`, `line`, `command`, `captured_at`, `raw_excerpt`를 둔다.
- static/runtime conflict를 `graph_conflicts.json` 또는 `graph.json.meta.conflicts`로 저장한다.
- 각 record에 `confidence: high | medium | low`를 둔다.

### P3. Stage C timing model이 default/fallback에 과하게 의존한다

관련 요구사항:

- FR-010: Timing Reduction
- FR-011: Bound Policy 관리
- NFR-004: Uncertainty Disclosure

현재 구현:

- task trigger가 기본 `periodic 50ms`로 생성된다.
- blocking은 기본 `50us estimate`로 들어간다.
- callback group은 기본 `MutuallyExclusive`, executor는 기본 `single_threaded`다.
- node-chain matching이 실패하면 해당 task를 모든 chain에 배정한다.
- E2E는 timestamp 기반 계산이 실패하면 callback WCET 합산으로 fallback한다.

문제:

모르는 값이 `unknown`이나 `needs_review`가 아니라 정상 값처럼 artifact에 들어간다. Stage E 입장에서는 이 값들이 확정된 계약처럼 보일 수 있다.

특히 다음은 위험하다.

- 실제 trigger period를 모르는 callback이 50ms periodic task로 모델링됨
- blocking 근거가 없는데 50us로 고정됨
- chain assignment 실패가 "모든 chain에 포함"으로 바뀜
- timestamp E2E 실패가 명확한 경고 없이 additive estimate로 대체됨

권장:

- fallback으로 값을 채우지 말고 `unknown`과 `estimate_source`를 명시한다.
- `tasks.yaml`에는 `evidence`와 `assumptions` 섹션을 둔다.
- chain assignment 실패 시 `unmapped_callbacks.yaml` 또는 readiness FAIL/WARN으로 보낸다.
- E2E additive fallback은 별도 `method: additive_estimate`와 `confidence: low`로 표시한다.

### P4. Stage D arrival model은 실제 arrival evidence가 아니다

관련 요구사항:

- FR-012: Communication Calibration
- FR-013: RMW Sensitivity

현재 구현:

- `T_min_us`와 `T_max_us`가 per-message inter-arrival timestamp에서 계산되지 않는다.
- nominal rate와 latency spread를 이용해 도착 간격을 추정한다.
- synthetic experiment result 함수가 코드에 존재한다.
- `arrival_model.yaml`의 topic별 model은 chain topic별 실제 측정이라기보다 sweep 전체 결과를 모든 topic에 적용하는 형태에 가깝다.

문제:

`arrival_model.yaml`이라는 이름은 Stage E가 도착 곡선/버스트 제약으로 사용할 수 있다는 의미를 준다. 하지만 현재 값은 실제 topic arrival measurement가 아니다. 이 차이를 명확히 표시하지 않으면 모델체커 입력이 잘못된 보수성을 갖게 된다.

권장:

- `arrival_model.yaml`에 `measurement_method`와 `evidence_type`을 명시한다.
- 실제 arrival timestamp 기반 값과 performance_test 기반 proxy 값을 분리한다.
- synthetic result는 제품 runtime 경로에서 제거하거나 test-only module로 격리한다.
- topic별로 어떤 experiment가 해당 topic을 대표하는지 mapping을 명시한다.

### P5. WARN 승인 없이 export된다

관련 요구사항:

- FR-015: Stage E Readiness Check
- FR-016: Export

현재 구현:

- export router는 FAIL만 block한다.
- WARN 항목은 사용자 승인 기록 없이 export 가능하다.
- frontend도 FAIL이 없으면 "모든 검사 통과"처럼 bundle 생성 버튼을 활성화한다.

문제:

low confidence, sample 부족, RMW 불일치, chain coverage 부족 같은 WARN은 Stage E 입력의 해석에 직접 영향을 준다. 사용자가 이 위험을 알고 승인했다는 기록이 export bundle에 남아야 한다.

권장:

- WARN 항목에 `ack_required: true`를 둘 수 있게 한다.
- export 전에 `readiness_acknowledgement.json`을 생성한다.
- export bundle에 readiness result와 acknowledgement를 포함한다.
- UI 문구는 "모든 검사 통과"가 아니라 "FAIL 없음, WARN 승인 필요"로 바꾼다.

2026-07-07 `real-evidence-pipeline` branch 보완:

- export readiness gate가 `readiness_result.json`을 생성하고 FAIL을 차단한다.
- WARN acknowledgement가 export 전에 요구되며, acknowledgement 상태가 readiness 결과에 반영된다.
- sample/demo seed evidence는 WARN으로 표시되고, `evidence_index.json` provenance와 함께 export된다.
- 남은 과제는 append-only acknowledgement history, export history, artifact revision audit log를 세션 모델에 통합하는 것이다.

### P6. 세션이 감사 가능한 분석 기록이 아니다

관련 요구사항:

- 6. 세션 요구사항
- NFR-003: Reproducibility

현재 구현:

- `SessionMeta`는 session ID, workspace path, stage status, readiness percentage 중심이다.
- command history, user approvals, user overrides, export history, artifact version history가 핵심 모델로 존재하지 않는다.
- artifact 저장 API는 파일 overwrite 중심이다.

문제:

현재 세션은 "진행 상태 저장소"이지 "검증 준비 증거 묶음"이 아니다. Stage E 입력을 받은 사람이 나중에 어떤 명령으로 어떤 값이 만들어졌는지 추적하기 어렵다.

권장:

- session에 append-only event log를 둔다.
- event type 예: `artifact_created`, `artifact_edited`, `contract_approved`, `command_started`, `command_finished`, `warning_acknowledged`, `export_created`.
- artifact는 overwrite 대신 revision을 남긴다.
- export bundle에는 session event summary를 포함한다.

### P7. workspace safety boundary가 불완전하다

관련 요구사항:

- NFR-002: Safety
- 첫 제품 제외: 사용자 ROS2 워크스페이스 직접 수정

현재 구현:

- 일부 path traversal check는 있다.
- 브라우저 업로드 workspace는 세션 디렉터리에 저장된다.
- 그러나 사용자가 서버 경로를 직접 입력할 수 있고, scan 대상이 허용 root 안에 있는지 강한 policy가 보이지 않는다.

문제:

로컬 웹앱은 사용자의 파일시스템을 볼 수 있다. 분석 대상 root와 artifact root가 엄격히 분리되어야 한다. 또한 source workspace는 read-only로 취급되어야 한다.

권장:

- workspace binding 시 allowed root policy를 둔다.
- 직접 경로 입력은 preflight와 사용자 승인 후 binding한다.
- source workspace에 write하지 않는다는 보장을 테스트로 둔다.
- generated sidecar/patch는 session artifact 안에만 생성한다.

## 3. 재사용 가능한 부분

### R1. 로컬 웹 워크벤치 형태

FastAPI backend와 React frontend 구조는 새 요구사항의 방향과 맞다. Ubuntu 로컬 backend가 ROS2 도구를 실행하고 browser UI가 조작하는 형태는 유지할 가치가 있다.

### R2. 세션별 artifact directory 구조

`~/.mc4ros2/sessions/{session_id}/A/B/C/D/export` 구조는 출발점으로 쓸 수 있다. 다만 새 시스템에서는 revision, event log, approvals, command history를 추가해야 한다.

### R3. WebSocket log streaming

장시간 실행되는 ROS2/tracing/performance_test 작업에는 실시간 log streaming이 필요하다. 현재 구조는 재사용 가능하다.

### R4. Stage별 router/service 분리

Stage A/B/C/D/export 라우터 분리는 유지할 수 있다. 다만 stage의 의미를 "자동 실행 단계"가 아니라 "artifact contract를 생산하고 승인하는 workflow"로 바꿔야 한다.

### R5. 도구 연동 경험

다음 연동 경험은 참고할 가치가 있다.

- `ros2` CLI query
- `ros2_tracing` session orchestration
- `tracetools_analysis` callback duration extraction
- `performance_test` wrapper
- Stage E bundle zip 생성

단, 기존 결과 포맷과 fallback 정책은 그대로 재사용하면 안 된다.

## 4. 재설계해야 하는 핵심 모델

### M1. Session Audit Model

새 session은 단순 stage status가 아니라 감사 가능한 evidence log여야 한다.

필수 구성:

- `session.json`
- `events.jsonl`
- `commands.jsonl`
- `approvals.jsonl`
- `artifacts/{artifact_name}/revisions/`
- `exports/{export_id}/`

### M2. Artifact State Model

artifact는 단순 파일이 아니라 상태를 가져야 한다.

상태 예:

- `draft`
- `candidate`
- `approved`
- `superseded`
- `generated`
- `user_modified`
- `exported`

### M3. Contract Approval Model

다음 artifact는 승인 없이는 downstream stage 입력으로 쓰지 않아야 한다.

- `chains.yaml`
- `qos_contract.yaml`
- bound policy
- readiness WARN acknowledgement
- final export

### M4. Evidence/Assumption Model

Stage E 입력 artifact에는 값뿐 아니라 증거와 가정이 필요하다.

예:

```yaml
wcet:
  C_wc_us: 3200
  evidence:
    source_trace: B/max_load/trace
    sample_count: 1420
    percentile: 99.9
    margin_pct: 20
  confidence: medium
```

예:

```yaml
blocking:
  B_wc_us: null
  source: unknown
  required_action: "confirm manually or add lock instrumentation"
```

## 5. 요구사항별 현재 상태 요약

| 요구사항 영역 | 현재 상태 | 판정 |
| --- | --- | --- |
| 로컬 웹 워크벤치 | FastAPI + React 구조 존재 | 재사용 가능 |
| 세션 저장 | stage status와 artifact directory 존재 | 부분 재사용 |
| 정적 discovery | launch/source parser 존재 | 재설계 필요 |
| runtime discovery | ROS2 CLI query 일부 존재 | 보강 필요 |
| graph.json | 기본 graph 생성 가능 | provenance 재설계 필요 |
| chain 후보 | heuristic/LLM 후보 가능 | 후보/승인 분리 필요 |
| QoS contract | 생성/수정 가능 | source/override 이력 부족 |
| trace 실행 | Stage B 구현 존재 | command/evidence 기록 보강 필요 |
| timing reduction | trace callback 분석 가능 | fallback/assumption 모델 재설계 필요 |
| arrival model | performance_test 기반 생성 가능 | 실제 arrival evidence와 분리 필요 |
| readiness check | readiness gate와 WARN acknowledgement 구현 | trace coverage/stale artifact/audit history 보강 필요 |
| export | zip bundle + readiness/evidence index 생성 가능 | append-only audit metadata 포함 필요 |

## 6. 권장 실행 순서

### 1단계: 새 데이터 모델 설계

먼저 구현하지 말고 다음 모델을 문서화한다.

- session audit schema
- artifact revision schema
- graph provenance schema
- chain approval schema
- readiness check schema

### 2단계: MVP를 Stage A + Export 중심으로 축소

처음부터 live trace와 performance_test를 완성하려 하지 않는다.

MVP는 다음까지만 목표로 한다.

1. workspace import
2. static discovery
3. graph with provenance
4. chain candidates
5. user-approved `chains.yaml`
6. user-approved `qos_contract.yaml`
7. readiness check
8. export bundle with audit metadata

### 3단계: Stage C는 existing trace input부터

live trace orchestration보다 먼저 existing trace를 입력받아 `tasks.yaml`을 만들게 한다. 이때 fallback을 제거하고 unknown/estimate를 명시한다.

### 4단계: Stage D는 "proxy calibration"과 "real arrival evidence"를 분리

처음에는 performance_test 결과를 communication proxy로만 표시한다. 실제 arrival model은 별도 evidence가 있을 때만 high-confidence로 승격한다.

## 7. 토의가 필요한 결정

### D1. 기존 구현을 어디까지 유지할 것인가

권장: 기존 구현은 reference로 유지하고, 새 구현은 별도 app 구조로 시작한다.

이유:

- 현재 모델은 자동 생성과 승인된 계약을 분리하지 않는다.
- provenance 없는 graph model은 나중에 고치기 어렵다.
- session audit model은 retrofit보다 처음부터 설계하는 편이 안전하다.

### D2. MVP 범위

권장: Stage A 계약 생성 + readiness/export로 시작한다.

이유:

- Stage E 입력 신뢰성은 Stage A 계약에서 시작된다.
- 잘못된 chain/QoS를 기준으로 Stage B/C/D를 돌리면 뒤의 모든 값이 무의미하다.

### D3. Stage D의 이름과 의미

권장: 지금의 Stage D는 `arrival_model`이 아니라 `communication_calibration` 또는 `communication_proxy`로 재정의한다.

이유:

- performance_test만으로 실제 topic arrival curve를 얻는 것은 어렵다.
- 이름이 과하면 Stage E 사용자가 값을 과신한다.

## 8. 최종 판단

현재 구현은 버릴 코드가 아니라, 새 시스템의 reference와 prototype으로 보는 것이 맞다.

하지만 현재 artifact model을 그대로 이어가면 새 요구사항의 핵심인 신뢰 가능한 Stage E 입력 패키지와 충돌한다. 특히 chain approval, graph provenance, timing assumption, WARN acknowledgement, session audit log는 새로 설계해야 한다.

다음 단계는 `NEW_MC4ROS2_ARCHITECTURE_KO.md`를 작성해 새 session/artifact/approval 중심 아키텍처를 정의하는 것이다.
