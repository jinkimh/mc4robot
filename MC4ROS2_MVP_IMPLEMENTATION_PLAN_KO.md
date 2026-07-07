# MC4ROS2 MVP 구현 플랜

작성일: 2026-06-23  
입력 문서: `NEW_MC4ROS2_REQUIREMENTS_KO.md`, `TODO.md`,
`CURRENT_IMPLEMENTATION_AUDIT_KO.md`  
목표: 단계별 확장을 염두에 둔 최소 GUI MVP 구현

## 1. 목표

MC4ROS2의 첫 구현 목표는 "완성된 ROS2 model checker"가 아니다. 목표는 로컬
ROS2 워크스페이스에서 Stage E가 소비할 수 있는 evidence bundle을 만들고,
그 bundle이 왜 넘겨도 되는지 또는 왜 아직 안 되는지 사용자가 이해하게 하는
최소 제품이다.

MVP는 다음 한 문장으로 정의한다.

> 사용자는 로컬 ROS2 프로젝트를 import하고, graph와 critical chain 계약을
> 검토/승인하고, 기존 trace 또는 sample trace 기반 timing artifact를 생성한
> 뒤, readiness gate가 통과한 경우에만 `stage_e_input.zip`을 export할 수
> 있어야 한다.

이 플랜은 GUI를 최소화한다. GUI는 stage별 복잡한 작업 화면이 아니라 다음
네 가지 판단을 빠르게 하게 만드는 workbench여야 한다.

1. 지금 세션의 readiness 상태가 무엇인가?
2. 어떤 artifact가 생성되었고 어떤 것은 아직 draft인가?
3. 어떤 값이 provenance, uncertainty, user override를 갖는가?
4. export를 막는 FAIL 또는 승인이 필요한 WARN은 무엇인가?

## 2. 확정 Premises

1. 기존 `mc4ros2/mc4ros2-web`는 버리지 않는다. 단, 새 요구사항의 핵심 모델을
   그대로 만족하지 못하므로 reference implementation으로 사용한다.
2. MVP는 Stage A-D 전체 자동화를 완성하지 않는다. Stage E-ready bundle을
   설명 가능하게 만드는 artifact contract와 readiness gate를 먼저 구현한다.
3. 자동 생성값은 계약이 아니다. `chains.yaml`, `qos_contract.yaml`,
   `verification_contract.yaml`, bound policy, WARN acknowledgement, export는
   사용자 승인 기록을 가져야 한다.
4. empirical estimate와 analytical upper bound는 절대 같은 의미로 취급하지
   않는다. 분석적으로 보장되지 않은 값은 `analytical_upper_bound`가 될 수 없다.
5. source ROS2 workspace는 read-only다. 필요한 변경은 session artifact 안의
   patch 또는 sidecar 제안으로만 남긴다.
6. GUI는 artifact viewer/editor와 readiness 중심으로 간다. 화려한 stage
   wizard보다 audit 가능한 작은 화면이 우선이다.

## 3. 접근안 비교

### Approach A: 기존 구현에 점진 패치

기존 Stage A-D 화면과 backend router를 유지하면서 provenance, approval,
readiness 기능을 하나씩 덧붙인다.

장점:

- 이미 FastAPI, React, WebSocket log streaming, Stage A-D 실행 코드가 있다.
- 초기 화면과 API를 적게 바꾸므로 당장 동작하는 데모를 빨리 만들 수 있다.

단점:

- 현재 모델은 자동 후보와 승인된 계약을 분리하지 않는다.
- artifact overwrite 중심이라 revision, event log, approval을 retrofit해야 한다.
- fallback 값이 정상 계약처럼 들어가는 구조를 나중에 걷어내기 어렵다.

판정: 데모 속도는 빠르지만 핵심 요구사항과 충돌한다. 추천하지 않는다.

### Approach B: Audit-Core 우선 MVP

새 session audit model, artifact contract, approval workflow, readiness engine을
먼저 만들고, 기존 parser/tool 실행 코드는 adapter로 끌어온다.

장점:

- `NEW_MC4ROS2_REQUIREMENTS_KO.md`의 핵심 thesis와 맞다.
- Stage B/C/D/live tracing을 나중에 붙여도 provenance와 uncertainty 모델이
  유지된다.
- 최소 GUI를 readiness와 artifact 상태 중심으로 단순하게 설계할 수 있다.

단점:

- 기존 UI의 stage별 flow 일부를 다시 연결해야 한다.
- 첫 milestone에서 live trace orchestration은 의도적으로 뒤로 밀린다.

판정: MVP와 장기 확장성을 동시에 만족한다. 이 플랜의 추천안이다.

### Approach C: CLI-first + thin GUI

artifact bundle 생성은 CLI로 만들고, GUI는 결과를 보여주는 얇은 viewer로 둔다.

장점:

- formal verification 연구 artifact로는 가장 단순하다.
- CI readiness gate로 확장하기 쉽다.

단점:

- 사용자가 chain, QoS, uncertainty를 검토하고 승인하는 제품 경험이 약하다.
- "로컬 웹 워크벤치"라는 확정 제품 방향과 맞지 않는다.

판정: 후속 CI/automation interface로는 좋지만 첫 제품 GUI MVP로는 부족하다.

## 4. 추천 아키텍처

추천안은 Approach B다. 핵심은 기존 stage runner를 중심에 두지 않고, session
audit core를 중심에 두는 것이다.

```text
Local ROS2 workspace (read-only)
  |
  v
Backend adapters
  - static discovery adapter
  - runtime ROS2 CLI adapter
  - imported/sample trace adapter
  - tracetools reducer adapter
  - communication calibration placeholder
  |
  v
Audit core
  - session event log
  - command log
  - artifact registry
  - artifact revision store
  - provenance index
  - uncertainty registry
  - approval / acknowledgement records
  |
  v
Readiness engine
  - artifact existence
  - cross-artifact consistency
  - uncertainty and WARN acknowledgement
  - export blocking policy
  |
  v
Minimal GUI
  - import/session dashboard
  - artifact list + viewer/editor
  - chain approval
  - uncertainty review
  - readiness/export
```

## 5. MVP 범위

### In Scope

- 로컬 ROS2 workspace 또는 package directory import
- read-only workspace binding과 preflight
- static discovery 기반 `graph.json` 생성
- graph field-level provenance 기록
- chain candidate 생성
- 사용자 승인 후 `chains.yaml` 생성
- 승인된 chain topic 기반 `qos_contract.yaml` 생성
- `verification_contract.yaml` 초안 생성 및 승인
- imported trace 또는 sample trace 등록
- trace reducer adapter interface
- `tasks.yaml`, `e2e.csv`, `timing_bounds.yaml`, `bounds_report.md` 생성
- empirical estimate와 analytical upper bound 구분
- uncertainty flag 집계 및 acknowledgement
- `arrival_model.yaml` placeholder 또는 imported/proxy evidence 수용 구조
- `rmw_sensitivity.md` placeholder
- readiness gate와 `readiness_result.json`
- `evidence_index.json`
- readiness 통과 시 `pipeline_summary.md`와 `stage_e_input.zip` export
- 2-5분 안에 첫 성공 경험을 제공하는 Demo Session
- Demo Session에서 바로 열 수 있는 sample workspace, sample trace, sample export preview
- backend/frontend를 함께 띄우는 단일 demo 실행 스크립트
- ROS2/LTTng/Python/Node 환경을 사전에 점검하는 environment check 스크립트
- preflight/readiness 오류 메시지 표준: 문제, 원인, 해결, 확인, 문서 링크
- 최소 GUI: dashboard, artifact viewer/editor, chain approval, uncertainty review,
  readiness/export

### Out of Scope For MVP

- live `ros2_tracing` orchestration hardening
- full response-time analysis
- full RMW sensitivity experiment runner
- real-time communication calibration automation
- UPPAAL/TChecker model generation
- model checking execution
- counterexample replay
- ROS2 workspace patch 적용
- cloud/remote-machine management

## 6. 구현 Milestones

### M0. Contract Freeze

목표: 구현 전에 artifact schema와 session schema를 고정한다.

산출물:

- `docs/contracts/session_audit_schema.md`
- `docs/contracts/artifact_registry_schema.md`
- `docs/contracts/provenance_schema.md`
- `docs/contracts/approval_schema.md`
- `docs/contracts/readiness_result_schema.md`
- JSON/YAML schema files for all MVP artifacts

완료 기준:

- `TODO.md`의 "Artifact Contract 확정" 항목이 모두 문서화된다.
- 각 artifact는 `state`, `revision`, `source`, `confidence`,
  `uncertainty_flags`, `approval_status` 중 필요한 필드를 가진다.
- schema validation test가 최소 1개 fixture에 대해 통과한다.

### M1. Session Audit Core

목표: stage 실행보다 먼저 감사 가능한 session 저장 구조를 만든다.

권장 저장 구조:

```text
~/.mc4ros2/sessions/{session_id}/
  session.json
  events.jsonl
  commands.jsonl
  approvals.jsonl
  acknowledgements.jsonl
  artifacts/
    graph.json/
      revisions/0001.json
      state.json
    chains.yaml/
      revisions/0001.yaml
      state.json
  evidence_index.json
  exports/
```

주요 작업:

- artifact registry service
- append-only event writer
- command execution log model
- artifact revision create/read/list API
- approval and acknowledgement API
- session resume API

완료 기준:

- artifact overwrite 없이 revision이 쌓인다.
- `contract_approved`, `artifact_created`, `artifact_edited`,
  `warning_acknowledged`, `export_created` event가 남는다.
- backend 재시작 후 session과 artifact history를 다시 읽을 수 있다.

### M2. Stage A MVP: Discovery Draft To Approved Contract

목표: graph와 chain/QoS/verification 계약의 후보와 승인을 분리한다.

주요 작업:

- 기존 static parser를 adapter로 감싼다.
- `graph.json`에는 node/topic/service/callback/QoS별 provenance를 넣는다.
- static/runtime conflict 표현을 모델에 추가한다.
- `chain_candidates.json`을 생성한다.
- 사용자가 승인한 후에만 `chains.yaml`을 생성한다.
- 승인된 chain topic만 `qos_contract.yaml`에 들어간다.
- `verification_contract.yaml` 초안을 생성하고 승인 상태를 기록한다.

최소 GUI:

- workspace import panel
- graph summary panel
- chain candidate list
- chain detail editor
- approve contract button
- QoS contract viewer/editor
- verification contract viewer/editor
- field provenance drawer

완료 기준:

- 자동 chain 후보만 있는 상태에서는 Stage C/D/export가 진행되지 않는다.
- `chains.yaml`의 모든 chain은 approval record를 가진다.
- QoS default나 inferred 값은 `derived_qos_default` 또는 낮은 confidence로 표시된다.

### M3. Trace Evidence Input MVP

목표: live tracing 전에 imported/sample trace로 Stage C 입력 경로를 검증한다.

주요 작업:

- imported trace 등록 API
- sample trace 등록 API
- `scenario_meta.json` 생성
- trace source type 구분: `observed_trace`, `sample_trace`, `imported_trace`
- partial failure 표현 모델
- trace coverage draft check

최소 GUI:

- trace source 선택
- scenario metadata form
- registered trace list
- coverage warning display

완료 기준:

- sample trace를 사용하면 `sample_trace` uncertainty flag가 생긴다.
- imported trace는 source path, 등록 시각, scenario ID를 가진다.
- trace가 approved chain을 덮지 못하면 readiness WARN 또는 FAIL로 연결된다.

### M4. Stage C MVP: Timing Evidence And Bound Kind Safety

목표: timing artifact를 만들되 모르는 값을 정상값으로 채우지 않는다.

주요 작업:

- trace reducer interface 정의
- 기존 `tracetools_analysis` 기반 reducer adapter 연결
- callback duration p50/p99/p99.9/observed worst 계산
- sample count와 confidence 계산
- chain E2E latency 계산
- `tasks.yaml`, `e2e.csv` 생성
- `timing_bounds.yaml` 생성
- `bounds_report.md` 생성
- bound kind safety validator

정책:

- fallback trigger period는 정상값으로 쓰지 않는다.
- unknown executor/callback group은 unknown으로 남긴다.
- additive E2E estimate는 `method: additive_estimate`, `confidence: low`로 표시한다.
- analytical proof가 없으면 `analytical_upper_bound`를 쓰지 않는다.

최소 GUI:

- timing summary table
- bound kind badges
- low-confidence and unknown assumption list
- bounds report viewer

완료 기준:

- `empirical_estimate_used_as_bound` 상황이 readiness에서 잡힌다.
- sample 부족, unknown executor semantics, unknown callback group semantics가
  uncertainty review에 표시된다.
- `timing_bounds.yaml`의 모든 값은 bound kind와 evidence reference를 가진다.

### M5. Stage D MVP: Communication Evidence Placeholder

목표: Stage D 자동화를 완성하지 않고도 Stage E bundle contract를 유지한다.

주요 작업:

- `arrival_model.yaml` schema 구현
- source type 분리: observed application traffic, bag playback, synthetic load,
  performance_test calibration, user override
- performance_test 결과는 proxy calibration으로만 표시
- `rmw_sensitivity.md` template 구현
- full RMW sensitivity runner는 feature flag로 남긴다.

최소 GUI:

- arrival model artifact viewer
- source type and confidence 표시
- RMW/QoS assumption summary

완료 기준:

- performance_test 결과가 실제 application arrival evidence처럼 표시되지 않는다.
- missing communication evidence는 readiness WARN/FAIL 정책에 연결된다.

### M6. Readiness Gate And Export

목표: export 버튼이 아니라 Stage E readiness 판단 모델을 만든다.

주요 작업:

- readiness check engine 구현
- check ID, severity, reason code, recommended action 모델
- artifact existence checks
- chain/task/topic consistency checks
- RMW consistency checks
- executor/callback group consistency checks
- trace coverage checks
- sample count/confidence checks
- manual override listing
- stale artifact checks
- partial failure export summary checks
- WARN acknowledgement policy
- FAIL blocks export policy
- `readiness_result.json`, `evidence_index.json`, `pipeline_summary.md`
- `stage_e_input.zip` manifest validation and export history

최소 GUI:

- readiness dashboard
- FAIL/WARN/INFO grouped list
- affected artifact jump links
- acknowledgement flow for WARN
- export screen with manifest preview

완료 기준:

- FAIL이 있으면 export가 불가능하다.
- WARN은 명시적 acknowledgement 없이는 export가 불가능하다.
- export bundle에는 readiness result, evidence index, command log reference,
  approval/acknowledgement summary가 포함된다.

### M7. MVP End-To-End Fixture

목표: 실제 ROS2 workspace 없이도 MVP 흐름을 반복 검증한다.

주요 작업:

- small ROS2 fixture project
- sample/imported trace fixture
- expected artifact snapshots
- readiness PASS fixture
- readiness FAIL fixture
- readiness PASS_WITH_WARNINGS plus acknowledgement fixture
- frontend smoke test for minimal GUI
- Demo Session fixture and sample export preview
- first-run smoke test for the demo path

완료 기준:

- 한 fixture로 import → graph → chain approval → trace registration → timing
  artifacts → readiness → export까지 통과한다.
- bound kind safety와 WARN acknowledgement regression test가 있다.
- `scripts/dev_demo.sh` 또는 동등한 진입점으로 Demo Session을 열고 2-5분 안에
  sample `stage_e_input.zip` preview까지 도달할 수 있다.

## 7. Minimal GUI 설계

GUI는 다섯 화면이면 충분하다. 단, 첫 진입은 내부 Stage A-D 이름보다 사용자가
해야 할 행동을 먼저 보여준다.

첫 화면의 권장 action label:

1. Start with Demo
2. Import Workspace
3. Review Graph & Chains
4. Choose Trace Evidence
5. Check Readiness
6. Export Stage E Bundle

Stage A-D 명칭은 내부 파이프라인과 고급 설명에서 유지하되, 초심자 경로의 기본
탭/버튼/문서 제목은 위 행동 중심 label을 우선한다.

### 1. Session Dashboard

목적: 사용자가 지금 무엇이 막혀 있는지 즉시 알게 한다.

표시:

- current session
- workspace binding status
- artifact state summary
- readiness status
- next required action
- latest event log

### 2. Artifact Workbench

목적: artifact를 보고, 제한된 편집을 하고, provenance를 확인한다.

표시:

- artifact list grouped by Stage A-D/Export
- state: draft, candidate, approved, stale, exported
- revision history
- JSON/YAML/CSV/Markdown viewer
- limited editor for approved fields
- field provenance drawer

### 3. Contract Review

목적: 자동 생성 후보를 사용자 승인 계약으로 바꾼다.

표시:

- chain candidates
- approved chains
- QoS contract
- verification contract
- approve/edit/reject actions
- approval history

### 4. Evidence And Uncertainty Review

목적: estimate와 assumption을 proof처럼 착각하지 않게 한다.

표시:

- uncertainty flags grouped by chain/topic/task/artifact
- confidence distribution
- sample count warnings
- unknown executor/callback group assumptions
- manual overrides
- acknowledgement controls

### 5. Readiness And Export

목적: Stage E에 넘길 수 있는지 최종 판단한다.

표시:

- overall status: PASS, PASS_WITH_WARNINGS, FAIL
- check list with reason codes
- required actions
- acknowledgement status
- manifest preview
- export history

## 8. Backend 모듈 경계

새 core를 다음 경계로 나눈다.

```text
backend/app/
  audit/
    events.py
    commands.py
    approvals.py
    acknowledgements.py
  artifacts/
    registry.py
    revisions.py
    schemas.py
    evidence_index.py
  contracts/
    graph.py
    chains.py
    qos.py
    verification.py
    timing.py
    communication.py
  stages/
    discovery_adapter.py
    trace_input.py
    timing_reducer.py
    communication_adapter.py
  readiness/
    engine.py
    checks.py
    policies.py
  export/
    manifest.py
    bundle.py
```

기존 `backend/app/stages/a_collector.py`, `b_runner.py`, `c_reducer.py`,
`d_planner.py`는 직접 중심 모델로 두지 않는다. 필요한 parser, CLI command,
trace reduction 코드를 adapter 뒤로 이동하거나 감싼다.

## 9. 데이터 모델 우선순위

가장 먼저 구현해야 할 모델은 다음 순서다.

1. `SessionAudit`
2. `ArtifactRecord`
3. `ArtifactRevision`
4. `ProvenanceRecord`
5. `UncertaintyFlag`
6. `ApprovalRecord`
7. `AcknowledgementRecord`
8. `ReadinessCheckResult`
9. `ExportManifest`

이 모델들이 없으면 Stage A-D 기능을 구현해도 Stage E-ready bundle의 신뢰성을
설명할 수 없다.

## 10. Readiness Check MVP 목록

MVP readiness는 최소 다음 check를 포함한다.

| Check ID | Severity | 설명 |
| --- | --- | --- |
| `artifact.graph.exists` | FAIL | `graph.json` 존재 |
| `artifact.chains.approved` | FAIL | 승인된 `chains.yaml` 존재 |
| `artifact.qos.approved` | FAIL | 승인된 `qos_contract.yaml` 존재 |
| `artifact.verification.approved` | FAIL | 승인된 `verification_contract.yaml` 존재 |
| `chain.deadline.present` | FAIL | 모든 chain deadline 존재 |
| `chain.tasks.covered` | FAIL/WARN | 모든 chain callback이 `tasks.yaml`에 연결 |
| `chain.topics.qos_covered` | FAIL | 모든 chain topic이 QoS contract에 있음 |
| `chain.topics.arrival_covered` | WARN | 모든 chain topic이 arrival model에 있음 |
| `timing.wcet.positive` | FAIL | WCET 값이 0보다 큼 |
| `timing.bound_kind.explicit` | FAIL | 모든 timing 값의 bound kind 명시 |
| `timing.analytical_bound.not_faked` | FAIL | empirical estimate를 analytical bound로 쓰지 않음 |
| `rmw.consistent` | WARN | graph/QoS/arrival RMW 가정 일치 |
| `executor.assumption.consistent` | WARN | graph/tasks/bounds executor 가정 일치 |
| `trace.coverage.approved_chains` | WARN/FAIL | trace가 승인된 chain을 덮음 |
| `uncertainty.warns.acknowledged` | FAIL | WARN acknowledgement 완료 |
| `artifact.stale.none_for_export` | FAIL | stale artifact export 금지 |
| `export.manifest.valid` | FAIL | zip manifest와 실제 파일 일치 |

## 11. 요구사항 추적

| 요구사항 | MVP 반영 위치 | 판정 |
| --- | --- | --- |
| FR-001 Project Import | M2, Session Dashboard | MVP 포함 |
| FR-002 Static Discovery | M2 | MVP 포함 |
| FR-003 Runtime Discovery | M2 adapter extension | 부분 포함, 충돌 모델 우선 |
| FR-004 Graph 생성 | M2 | MVP 포함 |
| FR-005 Chain 후보 생성 | M2 | MVP 포함 |
| FR-006 Chain 승인 | M2 Contract Review | MVP 포함 |
| FR-007 QoS Contract | M2 | MVP 포함 |
| FR-008 Verification Contract | M2 | MVP 포함 |
| FR-009 Trace Scenario 계획 | M3 | MVP 포함 |
| FR-010 Trace 실행 | 확장 포인트 1 | MVP 제외, imported/sample trace 우선 |
| FR-011 Empirical Timing Evidence Reduction | M4 | MVP 포함 |
| FR-012 Analytical Timing Bound Construction | M4 bound kind safety | 부분 포함, full RTA 제외 |
| FR-013 Bound Policy 관리 | M4 | MVP 포함 |
| FR-014 Communication Calibration | M5 | 부분 포함, proxy/source separation 우선 |
| FR-015 RMW Sensitivity | M5 placeholder, 확장 포인트 6 | MVP는 template만 포함 |
| FR-016 Artifact Viewer And Editor | Minimal GUI 2 | MVP 포함 |
| FR-017 Stage E Readiness Check | M6 | MVP 포함 |
| FR-018 Provenance And Evidence Index | M1, M6 | MVP 포함 |
| FR-019 Uncertainty Review | Minimal GUI 4, M6 | MVP 포함 |
| FR-020 Export | M6 | MVP 포함 |
| NFR-001 Local-First | 전체 아키텍처 | MVP 포함 |
| NFR-002 Safety | Premises, M2 | MVP 포함 |
| NFR-003 Reproducibility | M1, M6 | MVP 포함 |
| NFR-004 Uncertainty Disclosure | M4, M6, GUI 4 | MVP 포함 |
| NFR-005 Extensibility | Backend module boundary, 확장 포인트 | MVP 포함 |
| NFR-006 Compatibility | implementation 환경 기준 유지 | MVP 포함 |
| NFR-007 Performance | M7에서 fixture/perf smoke 추가 필요 | MVP 검증 항목 |

## 12. 테스트 전략

### Backend

- schema validation tests
- artifact revision tests
- approval and acknowledgement tests
- provenance index tests
- readiness PASS/FAIL/WARN tests
- bound kind safety tests
- export manifest tests
- imported/sample trace fixture tests

### Frontend

- session dashboard render test
- artifact state badge test
- chain approval flow test
- uncertainty acknowledgement flow test
- readiness export disabled/enabled state test

### End-To-End

- fixture import부터 export까지 한 번에 도는 MVP path
- Demo Session 시작부터 sample export preview까지 2-5분 안에 도달하는 path
- FAIL이 있으면 export button/API 모두 막히는 path
- WARN acknowledgement 후 PASS_WITH_WARNINGS export path
- 주요 preflight/readiness 오류가 문제, 원인, 해결, 확인, 문서 링크를 포함하는 path

## 13. 단계별 확장 포인트

MVP 이후 기능은 기존 core를 깨지 않고 다음 순서로 붙인다.

1. live `ros2_tracing` orchestration hardening
2. runtime discovery conflict resolution UI
3. full `tracetools_analysis` coverage and executor queue metrics
4. response-time analysis backend
5. full communication calibration using `performance_test`
6. RMW sensitivity runner
7. CI readiness gate
8. UPPAAL/TChecker model-generation adapter
9. Stage F counterexample replay and sidecar patch proposal

각 확장은 새 artifact source type 또는 adapter를 추가하는 방식으로 들어가야 한다.
session audit, provenance, uncertainty, approval, readiness policy는 그대로 유지한다.

## 14. 권장 첫 작업 순서

1. `docs/contracts/`에 MVP artifact schemas 작성
2. `backend/app/audit/`와 artifact revision store 구현
3. `readiness_result.json` schema와 readiness engine skeleton 구현
4. Stage A parser adapter에서 provenance 있는 `graph.json` 생성
5. `chain_candidates.json`과 승인된 `chains.yaml` 분리
6. 최소 GUI dashboard와 artifact workbench 구현
7. imported/sample trace registration 구현
8. timing reducer adapter와 bound kind safety 구현
9. uncertainty review와 WARN acknowledgement 구현
10. export manifest validation과 `stage_e_input.zip` 생성 구현
11. Demo Session fixture, `scripts/dev_demo.sh`, `scripts/check_env.sh` 구현
12. Quickstart 문서와 preflight/readiness 오류 메시지 표준 적용

## 15. MVP Definition Of Done

MVP는 다음 조건을 모두 만족해야 완료다.

- 사용자가 workspace를 import할 수 있다.
- `graph.json`에 field-level provenance가 있다.
- 자동 chain 후보와 승인된 chain contract가 분리되어 있다.
- `chains.yaml`, `qos_contract.yaml`, `verification_contract.yaml`은 approval
  record 없이 downstream 입력으로 쓰이지 않는다.
- imported/sample trace로 `tasks.yaml`, `e2e.csv`, `timing_bounds.yaml`,
  `bounds_report.md`를 만들 수 있다.
- empirical estimate와 analytical upper bound가 구분된다.
- uncertainty flag가 GUI와 readiness result에 모두 나타난다.
- FAIL은 export를 막는다.
- WARN은 acknowledgement 전까지 export를 막는다.
- `stage_e_input.zip`에는 artifact, readiness result, evidence index, manifest,
  approval/acknowledgement summary가 포함된다.
- fixture 기반 end-to-end test가 통과한다.
- Demo Session은 sample workspace와 sample trace를 사용해 graph/chains/readiness와
  sample export preview를 2-5분 안에 보여준다.
- 첫 사용자는 live tracing 설정 없이도 MC4ROS2의 핵심 가치인 evidence bundle과
  readiness 판단을 이해할 수 있다.
- 환경/preflight/readiness 실패 메시지는 문제, 원인, 해결 명령, 확인 명령, 문서
  링크를 포함한다.

## 16. 핵심 리스크와 대응

### R1. 기존 코드를 너무 많이 살리려는 위험

대응: stage runner보다 audit core를 먼저 만든다. 기존 코드는 adapter로만 재사용한다.

### R2. GUI가 stage wizard로 비대해지는 위험

대응: GUI는 dashboard, artifact workbench, contract review, uncertainty review,
readiness/export 다섯 화면으로 제한한다.

### R3. sample/imported trace가 proof처럼 보이는 위험

대응: source type과 uncertainty flag를 artifact와 UI에 강제로 표시한다.

### R4. readiness가 파일 존재 체크로 축소되는 위험

대응: readiness check ID와 reason code를 먼저 설계하고, export API가 readiness
engine 결과만 신뢰하게 만든다.

### R5. analytical bound 용어 오용 위험

대응: bound kind validator를 test gate로 둔다. 분석 모델이 없으면
`analytical_upper_bound`를 생성하지 못하게 한다.

### R6. 첫 사용자가 환경 설정에서 제품 가치를 보기 전에 이탈하는 위험

대응: Demo Session을 기본 첫 경로로 둔다. live tracing은 고급 모드로 분리하고,
처음 5분 안에는 sample workspace, sample trace, readiness, export preview만으로
제품의 핵심을 보여준다.

### R7. preflight/readiness 실패가 ROS2 문제인지 MC4ROS2 문제인지 모호한 위험

대응: 모든 주요 실패는 동일한 오류 메시지 구조를 사용한다. 최소 필드는
`problem`, `cause`, `fix_command`, `verify_command`, `docs_ref`다.

## 17. 다음 문서

이 플랜 다음에는 구현 전에 다음 문서를 작성하는 것이 맞다.

1. `MC4ROS2_MVP_CONTRACTS_KO.md`
2. `MC4ROS2_MVP_ARCHITECTURE_KO.md`
3. `MC4ROS2_MVP_GUI_SPEC_KO.md`
4. `MC4ROS2_MVP_TEST_PLAN_KO.md`
5. `MC4ROS2_QUICKSTART_KO.md`

이 문서들이 있어야 구현자가 Stage A-D 기능을 만들 때 "값을 어떻게 계산할까"보다
"이 값의 근거, 승인, 불확실성을 어떻게 보존할까"를 먼저 보게 된다.

문서는 다음 다섯 묶음으로 나눈다.

1. Quickstart: Demo Session 5분
2. Real Workspace: 내 ROS2 프로젝트 가져오기
3. Live Tracing: Stage B 실측 설정
4. Troubleshooting: preflight/readiness 오류 해결
5. Artifact Reference: graph/chains/tasks/readiness/export 의미

## 18. Eng Review 반영 사항

2026-06-25 `/plan-eng-review` 결과, 첫 구현 범위는 전체 M0-M7이 아니라
`M0 Contract Freeze` + `M1 Session Audit Core` + `M2 Stage A MVP` +
최소 `readiness_result.json` skeleton으로 고정한다. M3-M7은 이 core 위에
순차적으로 붙이는 후속 범위다.

### 18.1 첫 구현 범위

첫 구현은 다음 수직 절편을 끝까지 통과해야 한다.

```text
project/session start
  -> WorkspaceBinding 생성
  -> session artifact root 생성
  -> Stage A discovery adapter 실행
  -> graph.json draft revision 생성
  -> chain_candidates.json revision 생성
  -> user-approved chains.yaml revision 생성
  -> user-approved qos_contract.yaml revision 생성
  -> user-approved verification_contract.yaml revision 생성
  -> readiness_result.json skeleton 생성
```

첫 구현에서 제외하는 항목:

- imported/sample trace registration
- Stage C timing reducer
- Stage D communication evidence
- full export manifest validation
- `stage_e_input.zip` 생성
- full readiness/export GUI

### 18.2 필수 Architecture 보강

1. `readiness_result.json` schema와 최소 readiness engine skeleton은 M0-M2에
   포함한다. M0-M2 readiness는 `graph.json` 존재, 자동 후보와 승인 계약 분리,
   `chains.yaml` approval, `qos_contract.yaml` approval,
   `verification_contract.yaml` approval, stale dependency 여부만 판단한다.
2. `ApprovalRecord`는 승인 대상 artifact revision뿐 아니라 입력 dependency
   revision을 함께 기록한다. 예: `chains.yaml` approval은 기반이 된
   `graph.json` revision과 `chain_candidates.json` revision을 포함해야 한다.
3. dependency artifact가 변경되면 dependent contract는 stale이 된다. 예:
   `graph.json` revision이 바뀌면 기존 `chains.yaml`, `qos_contract.yaml`,
   `verification_contract.yaml` approval은 재검토 전까지 downstream 사용 불가다.
4. `WorkspaceBinding` contract를 추가한다. 필드는 최소 `source_root`,
   `binding_kind: uploaded_copy | direct_readonly`, `allowed_roots`,
   `artifact_root`, `write_policy: session_only`, `preflight_result`,
   `approved_at`을 포함한다.
5. 프로젝트/session 시작 시 artifact root directory를 먼저 만들고, 모든 생성물,
   sidecar, patch 제안은 그 아래에만 쓴다. source ROS2 workspace는 read-only로
   취급하며, Stage A adapter test가 source root에 write가 없음을 검증해야 한다.

### 18.3 첫 구현 파일 경계

최종 module map은 유지하되, 첫 구현은 다음 정도의 수직 절편 파일로 제한한다.

```text
backend/app/models/audit.py
backend/app/artifacts/registry.py
backend/app/artifacts/revisions.py
backend/app/audit/events.py
backend/app/audit/approvals.py
backend/app/readiness/engine.py
backend/app/stages/discovery_adapter.py
backend/app/routers/stage_a.py
```

`contracts/*`, `export/manifest.py`, Stage C/D adapter는 첫 구현에서 빈 wrapper로
만들지 않는다. 해당 내용은 schema 문서 또는 후속 phase에서 추가한다.

### 18.4 Contract 기본값 정책

새 contract schema에서는 근거 없는 기본값을 사실처럼 채우지 않는다.

- QoS, executor, deadline, trigger, callback group은
  `unknown | inferred | observed | user_override | approved` 같은 source/kind를
  가져야 한다.
- 근거 없는 `RELIABLE`, `depth=10`, `single_threaded`, `deadline=100ms` 기본값은
  contract fact가 될 수 없다.
- 불명확한 값은 `unknown`으로 남기고 readiness WARN/FAIL로 보낸다.

### 18.5 필수 Acceptance Tests

M0-M2 구현은 최소 다음 테스트를 포함해야 한다.

- `test_artifact_revisions.py`: artifact revision create/read/list는 기존 revision을
  overwrite하지 않는다.
- `test_dependency_bound_approvals.py`: approval은 대상 revision과 dependency
  revisions를 기록하고, dependency 변경 시 stale 처리된다.
- `test_workspace_binding.py`: project/session 시작 시 artifact root가 생성되고,
  source root write 시도가 실패하며, generated artifact는 artifact root 아래에만
  생성된다.
- `test_contract_schema_defaults.py`: QoS/executor/deadline/trigger unknown 값이
  근거 없는 기본값으로 변환되지 않는다.
- `test_readiness_engine_m0_m2.py`: unapproved, stale, unknown contract fact는
  readiness FAIL/WARN으로 나타난다.
- frontend contract review test: chain candidate는 명시적 approve action 전에는
  approved contract로 표시되거나 저장되지 않는다.

### 18.6 M0-M2 Performance Budget

Stage A static graph generation은 중간 규모 ROS2 workspace 기준 30초 이내를
목표로 한다. 첫 구현은 다음 guardrail을 둔다.

- scan 제외 경로: `build/`, `install/`, `log/`, `.git/`, `node_modules/`, `.venv/`,
  `venv/`
- 파일 수 또는 총 read byte 상한을 설정하고, 상한 초과 시 readiness WARN으로
  노출한다.
- field provenance index는 artifact viewer에서 lazy loading한다.
- medium fixture 기반 static discovery performance smoke test를 추가한다.

### 18.7 What Already Exists

- `backend/app/artifacts/store.py`의 `SessionStore`는 session directory와 stage
  directory 생성의 출발점으로 재사용한다.
- `backend/app/stages/a_collector.py`의 `scan_packages`, `parse_launch_files`,
  `parse_source_callbacks`, `query_ros2_runtime`은 `discovery_adapter.py` 뒤에서
  재사용한다.
- `backend/app/routers/stage_a.py`의 workspace upload와 Stage A task 실행 흐름은
  API wiring 참고 구현으로 재사용한다.
- `backend/app/artifacts/checklist.py`와 `backend/app/export/bundler.py`는 후속
  readiness/export 구현의 anti-pattern 참고 자료다. 새 export는 readiness engine
  결과만 신뢰해야 한다.

### 18.8 NOT In Scope For First Implementation

- Stage B imported/sample trace registration
- Stage C timing evidence and bound generation
- Stage D arrival model and RMW sensitivity
- `stage_e_input.zip` export
- live `ros2_tracing` orchestration
- model checker integration
- ROS2 workspace patch 적용
- cloud/remote machine execution

### 18.9 Failure Modes To Cover

| Codepath | Production failure mode | Required handling |
| --- | --- | --- |
| WorkspaceBinding | source workspace에 생성물을 잘못 씀 | source root write 금지 테스트, artifact root only write |
| Artifact revisions | 기존 artifact overwrite로 approval history 손실 | append-only revision test |
| Approval records | graph 변경 후 기존 chain approval이 계속 유효해 보임 | dependency revision stale check |
| Contract schemas | unknown QoS/executor가 기본값으로 둔갑 | default-as-fact rejection test |
| Readiness skeleton | unapproved contract가 downstream 입력으로 통과 | M0-M2 readiness FAIL |

### 18.10 Worktree Parallelization Strategy

첫 구현은 대부분 shared backend model/API를 만지므로 완전 병렬화보다 순차 구현이
안전하다.

| Step | Modules touched | Depends on |
| --- | --- | --- |
| Contract/schema docs | `docs/contracts/` | - |
| Audit/revision core | `backend/app/models/`, `backend/app/artifacts/`, `backend/app/audit/` | Contract/schema docs |
| WorkspaceBinding | `backend/app/models/`, `backend/app/artifacts/`, `backend/app/routers/` | Audit/revision core |
| Stage A adapter split | `backend/app/stages/`, `backend/app/routers/` | Audit/revision core, WorkspaceBinding |
| Readiness skeleton | `backend/app/readiness/`, `backend/app/routers/` | Audit/revision core, approvals |
| Frontend contract review | `frontend/src/` | backend API shape |

Execution order: docs와 backend core를 먼저 합치고, 그 뒤 Stage A adapter와
readiness skeleton을 순차 구현한다. Frontend는 backend API shape가 고정된 뒤
별도 worktree에서 병렬 진행할 수 있다.

## 19. DX Review 반영 사항

2026-06-25 `/plan-devex-review` 결과, MVP의 developer experience 목표는
"최대한 단순하게 하되 핵심은 살아있게"로 고정한다. 대상 사용자는 RT ROS2
developer이며, 첫 성공 경험은 실제 live tracing이 아니라 Demo Session으로
제공한다.

### 19.1 Target Developer Persona

```text
Who:       RT ROS2 developer preparing verification artifacts
Context:   로컬 ROS2 workspace를 Stage E-ready evidence bundle로 바꿔야 한다.
Tolerance: ROS2 고유 설정은 감수하지만, 불명확한 readiness/preflight 실패에는 약하다.
Expects:   Ubuntu/ROS2 전제, 명확한 setup command, artifact provenance,
           실패 시 바로 실행할 수 있는 해결 명령.
```

### 19.2 First Five Minutes

첫 5분의 목표는 실제 ROS2/LTTng 실측 성공이 아니다. 목표는 사용자가 MC4ROS2가
무엇을 만들고, 왜 Stage E에 넘겨도 되는지 또는 아직 안 되는지 이해하는 것이다.

권장 첫 경로:

```text
1. ./scripts/dev_demo.sh
2. 브라우저에서 Demo Session 자동 선택
3. sample graph.json, chains.yaml, readiness_result.json 확인
4. sample stage_e_input.zip preview 확인
```

Target TTHW(Time To Hello World)는 Demo Session 기준 2-5분이다. 실제 workspace
import와 live tracing은 다음 경로로 둔다.

### 19.3 Magical Moment

MC4ROS2의 첫 "된다" 순간은 sample ROS2 workspace가 graph, chain contract,
timing evidence, readiness result, Stage E bundle preview로 연결되는 장면이다.

이 순간은 브라우저에서 바로 보여야 한다. 사용자가 처음부터 ROS setup path,
overlay setup, ROS_DOMAIN_ID, LTTng 상태를 맞추게 만들면 제품의 핵심 가치보다
환경 디버깅을 먼저 경험하게 된다.

### 19.4 Stage B 단순화 정책

Stage B는 두 모드로 나눈다.

1. Sample/import trace mode: 기본 경로. sample trace로 timing artifact와
   readiness를 보여준다.
2. Live tracing mode: 고급 경로. ROS setup, tracing overlay, ROS_DOMAIN_ID,
   target process, LTTng preflight를 요구한다.

Live tracing은 MVP 가치의 일부지만 첫 성공 경로의 blocker가 되면 안 된다.

### 19.5 Error Message Standard

preflight/readiness/export 관련 주요 오류는 다음 구조를 따른다.

```text
문제: 사용자가 지금 무엇 때문에 막혔는가?
원인: 어떤 환경, artifact, dependency, approval 상태가 원인인가?
해결: 바로 실행하거나 클릭할 수 있는 fix command/action은 무엇인가?
확인: 고친 뒤 어떤 command/check로 확인하는가?
문서: 어느 troubleshooting/artifact reference 섹션을 보면 되는가?
```

예:

```text
문제: ros2 명령을 찾을 수 없습니다.
원인: backend 실행 환경에서 /opt/ros/humble/setup.bash가 source되지 않았습니다.
해결: source /opt/ros/humble/setup.bash 후 backend를 다시 실행하세요.
확인: ros2 node list
문서: Troubleshooting > ROS2 setup
```

### 19.6 DX Scorecard

| Dimension | Before | Target after plan changes |
| --- | ---: | ---: |
| Getting Started | 4/10 | 8/10 |
| Workflow/API | 5/10 | 8/10 |
| Errors/Debugging | 5/10 | 8/10 |
| Docs/Learning | 4/10 | 8/10 |
| Upgrade Path | 5/10 | 7/10 |
| Dev Environment | 4/10 | 8/10 |
| Community/Ecosystem | 3/10 | 6/10 |
| DX Measurement | 2/10 | 7/10 |

### 19.7 DX Measurement

MVP는 과한 analytics를 넣지 않는다. 단, 다음 값은 local-only event로 남겨 다음
DX review에서 실제 첫 경험을 평가할 수 있게 한다.

- Demo Session 시작부터 sample export preview까지 걸린 시간
- preflight 실패 reason code
- readiness FAIL/WARN 개수
- export preview 또는 export 성공 여부

### 19.8 Developer Perspective

RT ROS2 개발자는 새 대시보드를 설정하려고 오는 것이 아니라 Stage E에 넘길 수
있는 evidence bundle을 만들기 위해 온다. 따라서 첫 경험은 ROS_DOMAIN_ID,
LTTng, tracing overlay를 맞추는 일이 아니라 MC4ROS2가 어떤 산출물을 만들고,
왜 아직 export가 막히는지 또는 왜 넘겨도 되는지 보는 일이어야 한다.

현재 보이는 `mc4ros2-web/USER_MANUAL_KO.md` 경로는 Ubuntu, ROS2 Humble,
Python, Node, npm, `enable_all_tools.sh --install-system`, backend/frontend
분리 실행, Stage B context 설정을 먼저 보여준다. 이 경로는 실제 workspace와
live tracing에는 필요하지만 첫 5분 안에 제품 가치를 보여주는 경로로는 너무
무겁다. MVP의 primary path는 `./scripts/dev_demo.sh` 하나로 backend/frontend를
띄우고, 브라우저에서 Demo Session을 자동 로드한 뒤 sample `graph.json`,
`chains.yaml`, `readiness_result.json`, `stage_e_input.zip` preview를 보여주는
경로로 고정한다.

구성 정확성은 수동 확인이 아니라 자동 브라우저 검증으로 닫는다. Playwright MCP가
실행 환경에 있으면 Playwright MCP로 검증하고, 없으면 gstack-browse 동등 검증을
사용한다. 필수 검증 항목은 `/api/health`, Demo Session 생성/로드, `/api` proxy,
`/ws` WebSocket 연결, CORS origin, sample artifact 표시, export preview 접근이다.

### 19.9 Competitive DX Benchmark

| Tool | TTHW 추정 | DX 선택 | Source |
| --- | ---: | --- | --- |
| Foxglove | 2-5분 | free account, desktop app, tutorials, command palette로 data source 열기 | `https://docs.foxglove.dev/docs` |
| PlotJuggler | 2-5분 | `sudo snap install plotjuggler` 또는 `sudo apt install ros-$ROS_DISTRO-plotjuggler-ros`, 이후 `ros2 run plotjuggler plotjuggler` | `https://github.com/PlotJuggler/PlotJuggler` |
| ros2 trace | 5-10분+ | CLI는 단순하지만 LTTng/ROS 환경과 trace 해석 전제가 무겁다 | `docs/TOOLS_DESCRIPTION.md` |
| MC4ROS2 current manual | 10분+ | 환경 설치와 backend/frontend/live tracing 설정이 첫 화면에 온다 | `mc4ros2-web/USER_MANUAL_KO.md` |
| MC4ROS2 target | 2-5분 | `./scripts/dev_demo.sh`에서 Demo Session과 sample export preview를 바로 연다 | 이 플랜 |

### 19.10 Magical Moment Specification

선택한 delivery vehicle은 copy-paste demo command와 browser/config verification이다.

필수 동작:

1. `./scripts/dev_demo.sh`는 backend/frontend를 실행하고 충돌 포트와 누락 dependency를
   문제/원인/해결/확인 형식으로 보고한다.
2. Demo Session은 sample ROS2 workspace와 sample trace를 seed data로 사용한다.
3. 첫 화면은 `graph.json`, `chains.yaml`, timing evidence, readiness result,
   `stage_e_input.zip` preview가 연결되어 있음을 보여준다.
4. live tracing은 두 번째 경로로 남긴다. Demo Session 성공은 LTTng, target process,
   ROS_DOMAIN_ID 정합성에 의존하지 않는다.
5. Playwright MCP 또는 gstack-browse 검증은 API, WebSocket, CORS, sample artifact,
   export preview를 실제 브라우저에서 확인한다.

### 19.11 Developer Journey Map

| Stage | Developer does | Friction points | Status |
| --- | --- | --- | --- |
| Discover | MVP plan or manual을 열고 MC4ROS2가 Stage E-ready bundle을 만든다는 설명을 읽는다 | manual은 live tracing까지 한 번에 설명해 first-run 목표가 흐려진다 | quickstart를 Demo Session first로 분리 |
| Install | `./scripts/dev_demo.sh` 실행 | 현재 script가 아직 계획 항목이며 실제 파일로 고정되어야 한다 | P1 task |
| Hello World | 브라우저가 열리고 Demo Session 자동 선택 | backend/frontend proxy, CORS, WebSocket 설정이 맞아야 한다 | browser/config 검증 필수 |
| Real Usage | 실제 ROS2 workspace import와 live tracing 경로로 이동 | ROS setup, overlay setup, ROS_DOMAIN_ID, LTTng preflight가 복잡하다 | advanced path로 분리 |
| Debug | preflight/readiness/export 실패를 확인한다 | 일부 현재 오류는 문자열 detail 중심이라 fix command와 docs link가 약하다 | structured error payload 필수 |
| Upgrade | schema/API/docs 변경을 따라간다 | migration/deprecation 정책은 아직 약하다 | P2 follow-up |

### 19.12 First-Time Developer Confusion Report

```text
Persona: RT ROS2 developer preparing verification artifacts
Attempting: MC4ROS2 Demo Session

T+0:00  repo를 열고 MVP plan에서는 ./scripts/dev_demo.sh를 본다. 이 경로가 맞아 보인다.
T+0:30  실제 파일을 찾으면 dev_demo.sh와 quickstart가 아직 고정되어 있지 않다.
T+1:00  USER_MANUAL_KO.md로 가면 ROS2 Humble, Python, Node, npm, enable_all_tools.sh가 먼저 나온다.
T+2:00  backend/frontend를 별도 terminal에서 띄워야 하고, Stage B는 ROS setup, overlay, ROS_DOMAIN_ID를 요구한다.
T+3:00  제품이 만드는 evidence bundle을 보기 전에 환경 검증 문제를 먼저 풀고 있다.
Final   Demo Session first path와 browser/config verification이 없으면 2-5분 TTHW는 달성되지 않는다.
```

Addressed in plan:

- Demo Session first path를 P1 task로 유지한다.
- Playwright MCP/gstack-browse 동등 browser/config verification을 P1 acceptance로 추가한다.
- live tracing은 advanced path로 분리한다.
- preflight/readiness/export 오류 payload 표준을 P1로 유지한다.

### 19.13 What Already Exists

- FastAPI backend, React frontend, Vite proxy, nginx proxy, Docker compose 구조가 있다.
- `/api/health`, session/artifact/stage/export routers, WebSocket log endpoint가 있다.
- `enable_all_tools.sh`는 backend venv와 ROS2 tracing/performance toolchain 준비를 일부 자동화한다.
- `USER_MANUAL_KO.md`에는 local dev 실행, Stage B setup, troubleshooting 항목이 있다.
- `TOOLS_DESCRIPTION.md`에는 ros2 tracing, tracetools analysis, performance_test의 CLI/API 설명이 있다.

### 19.14 NOT In Scope For MVP

- hosted browser playground: 로컬 ROS2 workspace 신뢰 모델과 맞지 않으므로 후속 검토.
- full live tracing hardening: Demo Session 첫 성공을 막지 않도록 advanced path로 유지.
- cloud/remote ROS2 execution: 기존 MVP out-of-scope 유지.
- public analytics: DX measurement는 local-only event로 제한.
- full migration/codemod system: MVP에서는 schema/version notes와 deprecation warning 수준으로 시작.

### 19.15 DX Scorecard

| Dimension | Before | Target after plan changes | Notes |
| --- | ---: | ---: | --- |
| Getting Started | 4/10 | 8/10 | `dev_demo.sh`와 Demo Session이 실제 acceptance가 되면 2-5분 가능 |
| API/Workflow | 5/10 | 8/10 | session/artifact/readiness/export golden path를 하나로 묶어야 함 |
| Error Messages | 5/10 | 8/10 | problem/cause/fix/verify/docs_ref payload 필요 |
| Documentation | 4/10 | 8/10 | quickstart, real workspace, live tracing, troubleshooting 분리 |
| Upgrade Path | 5/10 | 7/10 | schema/version notes와 deprecation warning부터 필요 |
| Dev Environment | 4/10 | 8/10 | env check와 browser/config verification 필수 |
| Community/Ecosystem | 3/10 | 6/10 | examples/fixtures와 contribution path가 후속 필요 |
| DX Measurement | 2/10 | 7/10 | local-only TTHW/failure reason/export preview events 필요 |

Overall target: 8/10 for MVP plan DX. Current implementation/docs remain below that until
`dev_demo.sh`, quickstart split, structured errors, and browser/config verification ship.

DX principle coverage:

- Zero friction: gap until `dev_demo.sh` ships.
- Learn by doing: covered by Demo Session if sample artifacts are seeded.
- Fight uncertainty: gap until structured error payloads ship.
- Opinionated defaults + escape hatches: covered by sample/import trace default plus live tracing advanced path.
- Code in context: gap until quickstart shows complete commands and expected output.
- Magical moments: covered by sample export preview once browser-verified.

### 19.16 DX Implementation Checklist

- [ ] Time to hello world is 2-5 minutes for Demo Session.
- [ ] Installation/first run is one command: `./scripts/dev_demo.sh`.
- [ ] First run opens browser and shows meaningful sample export preview.
- [ ] Magical moment delivered via Demo Session and sample `stage_e_input.zip` preview.
- [ ] Playwright MCP or gstack-browse equivalent verifies API, WebSocket, CORS, artifact display, export preview.
- [ ] Every preflight/readiness/export error has problem, cause, fix, verify, docs link.
- [ ] API/workflow naming follows session -> artifact -> readiness -> export.
- [ ] Docs have copy-paste commands with expected output.
- [ ] Examples show sample workspace/sample trace, not only live tracing.
- [ ] Upgrade path documents schema/API changes and migration notes.
- [ ] Works in local dev and Docker proxy modes.
- [ ] Changelog or release notes capture user-visible DX changes.
- [ ] Local-only DX measurement records TTHW and common failure reasons.

## Implementation Tasks

Synthesized from `/plan-eng-review` and `/plan-devex-review` findings. Each task
derives from a specific finding above.

- [ ] **T1 (P1, human: ~0.5-1d / CC: ~20min)** — readiness — Add M0-M2 readiness skeleton
  - Surfaced by: Architecture Review — readiness/export is structurally too late.
  - Files: `backend/app/readiness/engine.py`, `backend/app/models/audit.py`, Stage A/readiness router wiring
  - Verify: `pytest backend/tests/test_readiness_engine_m0_m2.py`
- [ ] **T2 (P1, human: ~0.5d / CC: ~15min)** — approvals — Bind approvals to artifact dependency revisions
  - Surfaced by: Architecture Review — approval must point to exact input revisions.
  - Files: `backend/app/audit/approvals.py`, `backend/app/artifacts/revisions.py`, `backend/app/models/audit.py`
  - Verify: `pytest backend/tests/test_dependency_bound_approvals.py`
- [ ] **T3 (P1, human: ~0.5d / CC: ~20min)** — workspace — Add WorkspaceBinding and artifact-root-only writes
  - Surfaced by: Architecture Review — workspace read-only binding needs a concrete contract.
  - Files: `backend/app/models/audit.py`, `backend/app/artifacts/store.py`, `backend/app/routers/sessions.py`, `backend/app/routers/stage_a.py`
  - Verify: `pytest backend/tests/test_workspace_binding.py`
- [ ] **T4 (P2, human: ~0.5d / CC: ~15min)** — implementation shape — Limit first implementation to a vertical slice
  - Surfaced by: Code Quality Review — full module map is too broad for M0-M2.
  - Files: `backend/app/models/audit.py`, `backend/app/artifacts/registry.py`, `backend/app/artifacts/revisions.py`, `backend/app/audit/events.py`, `backend/app/audit/approvals.py`, `backend/app/readiness/engine.py`, `backend/app/stages/discovery_adapter.py`
  - Verify: reviewer confirms no placeholder modules outside the M0-M2 slice
- [ ] **T5 (P2, human: ~0.5d / CC: ~15min)** — contracts — Ban default-as-fact in new schemas
  - Surfaced by: Code Quality Review — old Stage A models encode unknowns as defaults.
  - Files: `docs/contracts/`, `backend/app/models/audit.py`, `backend/app/stages/discovery_adapter.py`
  - Verify: `pytest backend/tests/test_contract_schema_defaults.py`
- [ ] **T6 (P1, human: ~1d / CC: ~25min)** — tests — Add M0-M2 acceptance tests
  - Surfaced by: Test Review — required invariants are not concrete tests yet.
  - Files: `backend/tests/test_artifact_revisions.py`, `backend/tests/test_dependency_bound_approvals.py`, `backend/tests/test_workspace_binding.py`, `backend/tests/test_contract_schema_defaults.py`, `backend/tests/test_readiness_engine_m0_m2.py`, frontend contract review test file
  - Verify: `pytest` and `npm test`
- [ ] **T7 (P2, human: ~0.5d / CC: ~15min)** — performance — Add Stage A scan/provenance performance guardrails
  - Surfaced by: Performance Review — 30s static graph target needs M0-M2 guardrails.
  - Files: `backend/app/stages/discovery_adapter.py`, `backend/tests/test_stage_a_performance.py`
  - Verify: medium fixture static discovery smoke test under 30s
- [ ] **T8 (P1, human: ~0.5d / CC: ~20min)** — devex — Add 3-step Demo Session getting started path
  - Surfaced by: DX Review — first success currently starts with environment setup instead of product value.
  - Files: `scripts/dev_demo.sh`, `mc4ros2-web/frontend/src/`, `mc4ros2-web/backend/app/routers/sessions.py`, demo fixture artifacts
  - Verify: fresh checkout can reach Demo Session sample export preview in 2-5 minutes
- [ ] **T8b (P1, human: ~0.5d / CC: ~20min)** — devex/config — Add browser-based configuration accuracy verification
  - Surfaced by: DX Review — user requested Playwright MCP-style configuration accuracy checks, and `/api`, `/ws`, CORS, Vite proxy, Docker proxy, and sample export preview must be verified together.
  - Files: `scripts/dev_demo.sh`, browser verification script or docs, `mc4ros2-web/frontend/vite.config.ts`, `mc4ros2-web/frontend/nginx.conf`, `mc4ros2-web/backend/app/config.py`
  - Verify: Playwright MCP when available, otherwise gstack-browse equivalent, opens the app and checks `/api/health`, Demo Session load, WebSocket connect, sample artifact render, and export preview
- [ ] **T9 (P1, human: ~0.5d / CC: ~20min)** — trace evidence — Make sample/import trace the default first-run path
  - Surfaced by: DX Review — live Stage B tracing is too heavy for the first five minutes.
  - Files: `backend/app/stages/trace_input.py`, `backend/app/artifacts/`, `frontend/src/`, sample trace fixture
  - Verify: Demo Session creates timing/readiness artifacts without live LTTng
- [ ] **T10 (P1, human: ~0.5d / CC: ~15min)** — errors — Standardize preflight/readiness error payloads
  - Surfaced by: DX Review — failures need problem, cause, fix, verify, docs link.
  - Files: `backend/app/services/context_preflight.py`, `backend/app/readiness/engine.py`, Stage B/readiness routers, frontend error display
  - Verify: tests assert representative errors expose `problem`, `cause`, `fix_command`, `verify_command`, `docs_ref`
- [ ] **T11 (P2, human: ~0.5d / CC: ~15min)** — docs — Split docs into quickstart, real workspace, live tracing, troubleshooting, artifact reference
  - Surfaced by: DX Review — current manual mixes first-run, real setup, and Stage B details.
  - Files: `mc4ros2-web/USER_MANUAL_KO.md`, `MC4ROS2_QUICKSTART_KO.md`, docs troubleshooting/reference files
  - Verify: docs reviewer can follow Demo Session before reading live tracing setup
- [ ] **T12 (P2, human: ~0.5d / CC: ~15min)** — tooling — Add environment check script
  - Surfaced by: DX Review — developers need to know ROS2/LTTng/Python/Node readiness before running live mode.
  - Files: `scripts/check_env.sh`, `scripts/enable_all_tools.sh`, docs troubleshooting section
  - Verify: script reports PASS/WARN/FAIL with actionable commands
- [ ] **T13 (P3, human: ~0.5d / CC: ~10min)** — measurement — Add local-only DX measurement events
  - Surfaced by: DX Review — future reviews need measured TTHW and common failure reasons.
  - Files: `backend/app/audit/events.py`, `backend/app/models/audit.py`, frontend Demo Session instrumentation
  - Verify: Demo Session records start, first preview, preflight failures, readiness counts, export preview success

## GSTACK REVIEW REPORT

| Review | Trigger | Why | Runs | Status | Findings |
|--------|---------|-----|------|--------|----------|
| CEO Review | `/plan-ceo-review` | Scope & strategy | 0 | - | Not run |
| Codex Review | `/codex review` | Independent 2nd opinion | 0 | - | Not run |
| Eng Review | `/plan-eng-review` | Architecture & tests (required) | 1 | ISSUES FOLDED | 7 issues, 0 unresolved critical gaps |
| Design Review | `/plan-design-review` | UI/UX gaps | 0 | - | Not run |
| DX Review | `/plan-devex-review` | Developer experience gaps | 2 | ISSUES FOLDED | score: 4/10 -> 8/10 target, TTHW: 10+ min -> 2-5 min demo path, added browser/config verification requirement |

**VERDICT:** ENG + DX REVIEW COMPLETED. Implementation should proceed with the M0-M2 reduced scope, preserving the Demo Session first-run path, sample/import trace default, structured errors, and Playwright MCP or gstack-browse equivalent configuration verification.

NO UNRESOLVED DECISIONS
