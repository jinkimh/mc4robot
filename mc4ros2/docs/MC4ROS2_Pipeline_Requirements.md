# MC4ROS2 파이프라인 시스템 요구사항
## 웹 기반 ROS2 정형검증 준비 파이프라인 (단계 A–D)

> **문서 목적**: 단계 E(UPPAAL/TChecker 정형 모델 생성 & 모델체킹)에 필요한
> 입력 아티팩트를 생성하기 위한 단계 A–D 파이프라인 시스템의
> 기능·비기능·인터페이스 요구사항을 정의한다.

---

## 1. 시스템 컨텍스트

### 1.1 시스템 목적

로컬 ROS2 패키지를 대상으로 정형검증(모델체킹) 준비에 필요한
타이밍 분석 파이프라인을 웹 브라우저 기반 UI로 제공한다.
최종 출력물은 UPPAAL 또는 TChecker가 직접 소비할 수 있는
`tasks.yaml`, `arrival_model.yaml`, `qos_contract.yaml` 및
executor 구조 정보이다.

### 1.2 시스템 경계

```
[포함]
  - 웹 UI (SPA, 브라우저 실행)
  - 백엔드 서버 (로컬 머신 실행)
  - 단계 A-D 파이프라인 실행 엔진
  - 아티팩트 저장소 및 Export 기능

[제외]
  - 단계 E: UPPAAL/TChecker 모델 생성 및 모델체킹
  - 단계 F: 반례 재현 및 수정 루프
  - 원격 ROS2 시스템 접속
  - 클라우드 배포
```

### 1.3 이해관계자

| 역할 | 설명 |
|------|------|
| RT 개발자 | ROS2 패키지 개발, 체인 정의, 분석 결과 해석 |
| 정형검증 엔지니어 | tasks.yaml/arrival_model.yaml 소비, Stage E 수행 |
| 시스템 아키텍트 | QoS 계약 검토, 설계 결정 |

---

## 2. 기능 요구사항

---

### 2.1 공통 / 세션 관리

#### FR-SYS-001: 세션 생성 및 관리
- 시스템은 각 분석 작업을 독립적인 **세션**으로 관리해야 한다.
- 세션은 고유 ID를 가지며 모든 아티팩트는 세션 단위로 저장된다.
- 세션 목록 조회, 재개, 삭제 기능을 제공해야 한다.

#### FR-SYS-002: 파이프라인 단계 실행 제어
- 단계는 A → B → C → D 순으로 진행되어야 한다.
- 각 단계는 이전 단계의 핵심 산출물이 존재해야만 실행 가능해야 한다.
- 선행 단계의 아티팩트를 수동 수정한 후 이후 단계를 재실행할 수 있어야 한다.

#### FR-SYS-003: 실시간 실행 상태 제공
- 각 도구 실행 중 표준 출력/에러를 실시간으로 UI에 스트리밍해야 한다.
- 진행률(%)과 현재 실행 중인 서브 태스크를 표시해야 한다.
- 실행 실패 시 오류 메시지와 재시도 옵션을 제공해야 한다.

#### FR-SYS-004: 아티팩트 뷰어 및 편집기
- 모든 산출물(YAML, JSON, CSV, Markdown)을 브라우저에서 직접 조회할 수 있어야 한다.
- YAML/JSON 산출물은 인라인 편집 후 저장 가능해야 한다.
- 편집 이력(diff)을 보존해야 한다.

---

### 2.2 단계 A — 시스템 인벤토리 / 체인 고정

#### FR-A-001: 워크스페이스 탐색
- 사용자가 지정한 로컬 디렉토리에서 ROS2 워크스페이스를 탐색해야 한다.
- `package.xml`, `setup.py`, `CMakeLists.txt`를 파싱하여 패키지 목록을 추출해야 한다.
- launch 파일(`.launch.py`, `.launch.xml`, `.launch.yaml`)을 감지하고 목록화해야 한다.

#### FR-A-002: 정적 코드 분석
- launch 파일을 정적 분석하여 노드, 토픽, 서비스 연결을 추출해야 한다.
- 소스 코드에서 `create_subscription`, `create_publisher`, `create_timer`, `create_service` 호출을 파싱하여 콜백 목록을 추출해야 한다.
- callback_group 타입(`MutuallyExclusive`, `Reentrant`)을 추출해야 한다.
- executor 타입(`SingleThreadedExecutor`, `MultiThreadedExecutor`, `StaticSingleThreadedExecutor`)을 추출해야 한다.

#### FR-A-003: 런타임 ROS2 CLI 쿼리 (선택)
- ROS2 시스템이 실행 중인 경우 다음 CLI를 실행하여 실시간 정보를 수집해야 한다:
  - `ros2 node list`
  - `ros2 node info <node>`
  - `ros2 topic list -t`
  - `ros2 topic info -v <topic>`
  - `ros2 topic hz <topic>` (선택, timeout 지정)
- 런타임 정보와 정적 분석 결과를 병합하여 최종 그래프를 생성해야 한다.

#### FR-A-004: graph.json 생성
- 노드, 토픽, 서비스의 연결 그래프를 `graph.json`으로 저장해야 한다.
- 각 노드에 대해: ID, 패키지명, 실행파일명, 네임스페이스, 퍼블리셔 목록, 서브스크라이버 목록, 서비스 목록, callback_group 목록, executor 타입을 포함해야 한다.
- 각 토픽에 대해: 이름, 메시지 타입, 퍼블리셔 노드 목록, 서브스크라이버 노드 목록, QoS 설정을 포함해야 한다.

#### FR-A-005: RT-critical 체인 후보 자동 추론
- 그래프에서 sensor 입력 토픽 → 처리 노드 체인 → actuator 출력 토픽 패턴을 탐지해야 한다.
- 체인 후보를 최소 1개, 최대 5개 자동 생성하고 우선순위를 부여해야 한다.
- 추론 근거(경로 길이, 구독자 수, 토픽 타입 패턴)를 함께 제시해야 한다.

#### FR-A-006: chains.yaml 확정
- 자동 추론된 체인 후보를 UI에서 검토, 편집, 추가, 삭제할 수 있어야 한다.
- 확정된 체인은 `chains.yaml`로 저장되며 각 체인에 deadline_ms를 지정해야 한다.
- 최소 1개, 최대 3개의 체인을 분석 대상으로 고정해야 한다.

#### FR-A-007: qos_contract.yaml 생성
- 분석 대상 체인에 포함된 모든 토픽의 QoS 설정을 추출해야 한다.
- QoS 설정: `reliability`, `durability`, `depth`, `deadline_ms`, `lifespan_ms`를 포함해야 한다.
- 사용자가 QoS 계약을 수동으로 오버라이드하고 저장할 수 있어야 한다.

#### FR-A-008: 그래프 시각화
- 노드–토픽–서비스 연결 그래프를 인터랙티브하게 시각화해야 한다.
- 노드 클릭 시 상세 정보(callback 목록, QoS 등)를 표시해야 한다.
- 선택된 체인을 그래프에서 색상으로 강조 표시해야 한다.
- 노드/토픽 필터링, 줌 인/아웃, 레이아웃 변경이 가능해야 한다.

---

### 2.3 단계 B — 타임라인 증거 수집 (ros2_tracing)

#### FR-B-001: 시나리오 정의
- 사용자가 복수의 트레이싱 시나리오를 정의할 수 있어야 한다.
- 기본 시나리오: `normal`(정상), `max_load`(최대부하), `burst`(버스트 주입).
- 각 시나리오에 대해 수집 시간(초), 워밍업 시간(초), 부하 설정을 지정할 수 있어야 한다.

#### FR-B-002: tracepoint Preset 선택
- 목적별 tracepoint preset을 제공해야 한다:
  - `callback_wcet`: `rclcpp_callback_start`, `rclcpp_callback_end`
  - `executor_queue`: `rclcpp_executor_*` 이벤트
  - `dds_latency`: DDS 계층 이벤트
  - `full`: 위 전체 (고오버헤드 주의)
- 커스텀 tracepoint 집합 지정도 가능해야 한다.

#### FR-B-003: 트레이싱 세션 자동화
- `ros2 trace` 명령을 자동으로 구성하고 실행해야 한다.
- 워밍업 대기 후 트레이스 수집을 시작해야 한다.
- 시나리오별 부하 생성기(더미 퍼블리셔, `stress-ng`)를 자동으로 시작/종료해야 한다.
- 트레이스 수집 완료 후 LTTng 세션을 정상 종료해야 한다.

#### FR-B-004: scenario_meta.json 자동 기록
- 각 시나리오 실행 후 다음 정보를 `scenario_meta.json`으로 자동 저장해야 한다:
  - 수집 일시, RMW 구현, OS 커널 버전, CPU 코어 수
  - CPU 거버너 설정, RT 커널 여부
  - 부하 설정(stress 레벨, 추가 퍼블리셔 목록)
  - 사용된 tracepoint 목록, trace 파일 경로

#### FR-B-005: 더미 입력 자동 생성
- 실행에 필요한 토픽이 없을 경우 더미 퍼블리셔를 자동으로 생성해야 한다.
- `ros2 interface show <type>`을 통해 메시지 타입을 분석하고 최소 유효 메시지를 생성해야 한다.
- bag 파일이 제공된 경우 `ros2 bag play`로 입력을 대체해야 한다.

#### FR-B-006: 트레이스 파일 관리
- 시나리오별로 LTTng CTF 형식 트레이스를 분리 저장해야 한다.
- 트레이스 파일 크기, 이벤트 수, 수집 시간을 UI에 표시해야 한다.
- 개별 트레이스 파일 다운로드를 지원해야 한다.

---

### 2.4 단계 C — 상한 추정 / 태스크셋 생성 (tracetools_analysis)

#### FR-C-001: 트레이스 분석 실행
- `tracetools_analysis`를 통해 각 콜백의 실행시간(duration) 분포를 추출해야 한다.
- executor 큐잉 시간을 추출하여 jitter 근사값을 계산해야 한다.
- 체인별 E2E latency를 콜백 완료 타임스탬프 기반으로 계산해야 한다.

#### FR-C-002: 상한화 정책 적용
- 다음 파라미터를 사용자가 설정할 수 있어야 한다:
  - `percentile`: C_wc 추정 백분위 (기본: 99.9)
  - `margin_pct`: 상한 마진(%) (기본: 20%)
  - `outlier_removal`: 이상치 제거 방식 (IQR / 3σ / 없음)
  - `scenario_policy`: 시나리오 중 최악값 선택 또는 지정 시나리오 사용
- 설정 변경 시 결과를 즉시 재계산하여 미리보기해야 한다.

#### FR-C-003: tail 특성 분석
- 각 콜백 duration 분포의 heavy-tail 여부를 통계적으로 분석해야 한다.
  - 지표: 첨도(kurtosis), Pareto 분포 적합도
- heavy-tail 감지 시 percentile 상향 조정을 권고해야 한다.
- 시나리오별 분포 변동 계수(CV)를 계산하고 민감도 등급을 부여해야 한다.

#### FR-C-004: tasks.yaml 생성
- 분석 대상 체인에 포함된 모든 콜백에 대해 태스크 레코드를 생성해야 한다.
- 각 태스크는 다음 필드를 포함해야 한다:
  - `id`, `name`, `node`, `callback_type`, `topic`
  - `trigger` (type, period_ms 또는 도착 기반)
  - `wcet` (C_wc_us, percentile, margin, p50, p99)
  - `jitter` (J_wc_us, source)
  - `blocking` (B_wc_us, source)
  - `callback_group`, `executor`, `chain_ids`
  - `confidence` (high/medium/low, 샘플 수 기반)

#### FR-C-005: e2e.csv 생성
- 체인별, 시나리오별 E2E latency 통계를 CSV로 저장해야 한다.
- 컬럼: `chain_id`, `scenario`, `p50_ms`, `p99_ms`, `p99_9_ms`, `wc_ms`, `deadline_ms`, `status`
- `status`: `SAFE` (마진 > 20%) / `MARGINAL` (0–20%) / `VIOLATED` (마진 < 0)

#### FR-C-006: bounds_report.md 생성
- 다음 내용을 포함한 마크다운 리포트를 자동 생성해야 한다:
  - 위험 콜백 목록 (CV > 0.3 또는 heavy-tail)
  - 체인별 마진 표
  - MARGINAL/VIOLATED 체인에 대한 권고사항
  - 상한화 정책 적용 근거

#### FR-C-007: 분포 시각화
- 콜백별 duration 히스토그램을 시각화해야 한다.
  - 상한선(C_wc), percentile 라인 오버레이
- 체인별 E2E latency CDF 차트를 시나리오별로 오버레이 표시해야 한다.
- deadline 라인을 CDF 차트에 표시하여 초과 확률을 직관적으로 보여야 한다.

#### FR-C-008: tasks.yaml 수동 편집
- 생성된 tasks.yaml을 UI에서 직접 편집하고 저장할 수 있어야 한다.
- 수동 편집된 필드는 "사용자 오버라이드"로 표시되어야 한다.

---

### 2.5 단계 D — 통신/버스트 캘리브레이션 (performance_test)

#### FR-D-001: QoS Sweep 매트릭스 생성
- 분석 대상 토픽에 대해 다음 차원의 테스트 매트릭스를 자동 생성해야 한다:
  - 메시지 크기 (bytes): 복수 값 지정
  - 전송 레이트 (Hz): 복수 값 지정
  - QoS depth: 복수 값 지정
  - RMW 구현: 복수 선택
  - reliability: RELIABLE / BEST_EFFORT
- 총 테스트 조합 수와 예상 소요 시간을 표시해야 한다.

#### FR-D-002: performance_test 실행
- ApexAI performance_test 도구를 각 조합에 대해 순차(또는 병렬) 실행해야 한다.
- 각 테스트의 실행 시간(기본 60초), 워밍업 시간을 설정할 수 있어야 한다.
- latency (p50, p99, p99.9, max), throughput (Mbps), 패킷 손실률을 수집해야 한다.

#### FR-D-003: 버스트 특성 측정
- 각 토픽에 대해 다음 버스트 파라미터를 측정해야 한다:
  - `T_min`: 최소 inter-arrival 시간 (μs)
  - `burst(Δt, b)`: 지정 시간 창(Δt) 내 최대 도착 메시지 수 b
  - drop 조건: QoS depth 초과 시 손실이 발생하는 전송 레이트

#### FR-D-004: arrival_model.yaml 생성
- 측정 결과를 정형검증 입력 포맷으로 변환해야 한다.
- 토픽별 레코드: 이름, 타입, 퍼블리셔, RMW, QoS 설정
- 도착 파라미터: `nominal_rate_hz`, `T_min_us`, `T_max_us`
- 버스트 파라미터: `window_ms`, `max_messages`, `model` (leaky_bucket 등)
- drop 조건: `max_depth`, `drop_rate_at_2x_load`
- latency 통계: p50, p99, p99.9, worst_case

#### FR-D-005: RMW 민감도 분석
- 동일 조건에서 RMW 구현 간 latency/throughput/drop 비교 테이블을 생성해야 한다.
- 정형모델 보수성 결정을 위한 RMW 선택 권고사항을 제공해야 한다.
- 선택된 RMW 기준으로 다른 RMW 사용 시 필요한 상한 증가 비율을 제시해야 한다.

#### FR-D-006: rmw_sensitivity.md 생성
- 토픽별 RMW 비교 결과를 마크다운 표로 저장해야 한다.
- 정형모델에서 사용할 RMW 및 보수성 수준에 대한 권고를 포함해야 한다.

---

### 2.6 Stage E 입력 패키지 Export

#### FR-E-001: 호환성 체크리스트 검증
- Export 전에 다음 항목을 자동 검증해야 한다:
  - tasks.yaml 완전성: 모든 체인 콜백이 포함되었는가
  - 모든 C_wc > 0
  - arrival_model의 T_min이 trigger period와 충돌하지 않는가
  - arrival_model 토픽이 qos_contract에 존재하는가
  - 모든 체인에 deadline_ms가 정의되었는가
  - 최소 샘플 수 미달 태스크 경고
- 체크 결과(PASS/WARN/FAIL)를 항목별로 표시해야 한다.

#### FR-E-002: 번들 생성 및 다운로드
- 다음 파일을 포함한 ZIP 번들을 생성해야 한다:
  - `graph.json`, `chains.yaml`, `qos_contract.yaml`, `verification_contract.yaml` (필수)
  - `tasks.yaml`, `timing_bounds.yaml`, `e2e.csv` (필수)
  - `arrival_model.yaml`, `rmw_sensitivity.md` (필수)
  - `bounds_report.md` (필수)
  - `readiness_result.json`, `evidence_index.json` (자동 생성, 필수)
  - `scenario_meta/*.json` (필수)
  - `pipeline_summary.md` (자동 생성)
- ZIP 번들을 브라우저에서 직접 다운로드할 수 있어야 한다.

#### FR-E-003: pipeline_summary.md 자동 생성
- 전체 파이프라인 실행 요약을 마크다운으로 자동 생성해야 한다.
- 발견된 노드/토픽 수, 확정 체인 수, 시나리오 수, 분석 콜백 수를 포함해야 한다.
- MARGINAL/VIOLATED 체인 목록과 권고사항을 강조 표시해야 한다.
- Stage E 준비 상태 체크리스트를 포함해야 한다.

---

## 3. 비기능 요구사항

### 3.1 성능

| ID | 요구사항 |
|----|----------|
| NFR-PERF-001 | graph.json 생성 (정적 분석): 1,000 노드 기준 30초 이내 |
| NFR-PERF-002 | C-Reducer 분석: 10만 트레이스 이벤트 기준 60초 이내 |
| NFR-PERF-003 | UI 응답: 차트/테이블 렌더링 2초 이내 |
| NFR-PERF-004 | WebSocket 로그 지연: 500ms 이내 |

### 3.2 신뢰성

| ID | 요구사항 |
|----|----------|
| NFR-REL-001 | 도구 실행 실패 시 오류 메시지와 재시도 옵션 제공 |
| NFR-REL-002 | 세션 복구: 서버 재시작 후 이전 세션 아티팩트 접근 가능 |
| NFR-REL-003 | 부분 실패: 일부 시나리오 트레이싱 실패 시 나머지 시나리오는 계속 진행 |
| NFR-REL-004 | 모든 도구 실행 명령 로그를 세션별로 영구 저장 |

### 3.3 보안 및 안전성

| ID | 요구사항 |
|----|----------|
| NFR-SEC-001 | 워크스페이스 경로는 사용자가 명시적으로 지정한 디렉토리 하위로만 접근 제한 |
| NFR-SEC-002 | 시스템 수정(launch 패치, 파라미터 변경)은 항상 diff 형태로 제시하고 사용자 승인 후 적용 |
| NFR-SEC-003 | ROS2 CLI 실행은 샌드박스 subprocess로 실행하며 timeout을 강제 |
| NFR-SEC-004 | 파이프라인 실행이 원본 ROS2 워크스페이스 파일을 직접 수정하지 않아야 함 |

### 3.4 사용성

| ID | 요구사항 |
|----|----------|
| NFR-UX-001 | 각 단계에서 다음 단계를 위해 무엇이 필요한지 명확하게 안내 |
| NFR-UX-002 | 자동 추론 결과에 대한 근거(rationale)를 항상 함께 표시 |
| NFR-UX-003 | WARN/FAIL 항목은 색상(노란/빨간) 뱃지로 즉시 식별 가능해야 함 |
| NFR-UX-004 | 모든 YAML/JSON 산출물은 문법 강조(syntax highlight) 표시 |
| NFR-UX-005 | 긴 실행 작업에 대해 취소(Cancel) 기능 제공 |

### 3.5 호환성

| ID | 요구사항 |
|----|----------|
| NFR-COMPAT-001 | ROS2 Humble 이상 지원 |
| NFR-COMPAT-002 | RMW: `rmw_cyclonedds_cpp`, `rmw_fastrtps_cpp` 지원 |
| NFR-COMPAT-003 | OS: Ubuntu 22.04 / 24.04 (LTTng 지원 환경) |
| NFR-COMPAT-004 | 브라우저: Chrome/Edge/Firefox 최신 버전 |
| NFR-COMPAT-005 | Stage E 출력: TChecker `.ta` 및 UPPAAL `.xml` 포맷 모두 호환 가능한 IR 유지 |

### 3.6 확장성

| ID | 요구사항 |
|----|----------|
| NFR-EXT-001 | 새 트레이싱 도구(예: Perfetto) 플러그인 추가 가능한 B-Runner 인터페이스 |
| NFR-EXT-002 | 상한화 정책 엔진은 외부 Python 플러그인으로 교체 가능 |
| NFR-EXT-003 | arrival_model 포맷은 Stage E 이외의 분석 도구에서도 재사용 가능하도록 표준화 |

---

## 4. 인터페이스 요구사항

### 4.1 사용자 인터페이스

#### IR-UI-001: 파이프라인 진행 표시줄
- 헤더 또는 사이드바에 A → B → C → D → Export 단계 진행 상태를 표시한다.
- 각 단계의 상태: 미실행(회색), 실행 중(파란), 완료(초록), 실패(빨간), 경고(노란)

#### IR-UI-002: 실시간 로그 패널
- 화면 하단에 고정된 실시간 로그 패널을 제공한다.
- 로그 레벨 필터(INFO/WARN/ERROR) 및 검색 기능을 지원한다.
- 로그를 텍스트 파일로 저장할 수 있어야 한다.

#### IR-UI-003: Stage E 준비도 위젯
- 상시 표시되는 준비도 지표 (0–100%)를 제공한다.
- 미완료 항목 목록을 클릭 시 해당 단계로 이동한다.

#### IR-UI-004: 아티팩트 파일 탐색기
- 세션의 전체 아티팩트를 트리 구조로 탐색할 수 있어야 한다.
- 파일 클릭 시 뷰어가 열리고 편집 가능한 파일은 편집 버튼을 제공한다.

### 4.2 외부 도구 인터페이스

#### IR-EXT-001: ROS2 CLI
- `ros2` 명령을 subprocess로 실행하며 `ROS_DOMAIN_ID` 환경 변수를 전달한다.
- 실행 환경에 ROS2가 source된 상태를 전제한다 (또는 source 스크립트 경로 설정).

#### IR-EXT-002: ros2_tracing
- `ros2 trace` CLI 또는 launch action을 통해 LTTng 세션을 제어한다.
- tracepoints는 문자열 목록으로 전달하며 표준 `ros2_tracing` tracepoint 이름을 사용한다.

#### IR-EXT-003: tracetools_analysis
- Python API (`tracetools_analysis.analysis`) 또는 CLI를 통해 실행한다.
- 출력 결과(pandas DataFrame)를 내부 데이터 모델로 변환한다.

#### IR-EXT-004: performance_test (ApexAI)
- `performance_test` CLI 실행 파일을 subprocess로 실행한다.
- 결과 CSV 파일 경로를 파싱하여 내부 데이터 모델로 변환한다.

### 4.3 데이터 인터페이스

#### IR-DATA-001: 세션 아티팩트 디렉토리 구조
```
~/.mc4ros2/sessions/{session_id}/
  ├── A/
  │   ├── graph.json
  │   ├── chains.yaml
  │   └── qos_contract.yaml
  ├── B/
  │   ├── normal/
  │   │   ├── trace/
  │   │   └── scenario_meta.json
  │   ├── max_load/
  │   └── burst/
  ├── C/
  │   ├── tasks.yaml
  │   ├── e2e.csv
  │   └── bounds_report.md
  ├── D/
  │   ├── sweep_results/
  │   ├── arrival_model.yaml
  │   └── rmw_sensitivity.md
  ├── export/
  │   ├── stage_e_input.zip
  │   └── pipeline_summary.md
  └── session.json        ← 세션 메타데이터 + 실행 이력
```

#### IR-DATA-002: Stage E 출력 아티팩트 포맷
- `tasks.yaml`: 정의는 §2.4 FR-C-004 스펙을 따른다.
- `arrival_model.yaml`: 정의는 §2.5 FR-D-004 스펙을 따른다.
- `qos_contract.yaml`: 정의는 §2.2 FR-A-007 스펙을 따른다.
- 모든 파일은 UTF-8 인코딩, YAML 1.2 문법을 준수한다.

---

## 5. 제약 조건

### 5.1 기술 제약

| ID | 제약 | 이유 |
|----|------|------|
| CON-001 | 백엔드는 ROS2가 설치된 동일 머신에서 실행 | CLI/tracing 도구 직접 실행 필요 |
| CON-002 | LTTng tracing은 root 또는 tracing 그룹 멤버십 필요 | LTTng 커널 모듈 접근 |
| CON-003 | performance_test는 별도 설치 및 빌드 필요 | 패키지 자동 설치 불포함 |
| CON-004 | Stage E(모델체킹) 실행은 이 시스템의 범위 외 | UPPAAL/TChecker 별도 실행 |

### 5.2 알려진 한계

| ID | 한계 | 대응 방안 |
|----|------|-----------|
| LIM-001 | 하드웨어 센서/드라이버가 실제로 필요한 패키지는 완전한 mocking 불가 | 최소 기능 경로(minimal viable chain)만 대상 |
| LIM-002 | tracing 오버헤드가 측정값을 왜곡할 수 있음 | 오버헤드 비교 실험 자동 포함, 보고서에 명시 |
| LIM-003 | 트레이스가 커버하지 못한 드문 실행 패턴은 상한에 반영 안 됨 | confidence 레벨로 명시, 사용자에게 경고 |
| LIM-004 | B_wc(blocking) 추정은 proxy 기반이며 부정확할 수 있음 | source 필드에 "estimate" 명시 |

---

## 6. 검증 기준

### 6.1 단계별 완료 기준

| 단계 | 완료 기준 |
|------|-----------|
| A | `graph.json`, `chains.yaml` (≥1 체인), `qos_contract.yaml` 모두 존재 |
| B | 최소 1개 시나리오 트레이스 완료, `scenario_meta.json` 존재 |
| C | `tasks.yaml` (모든 체인 콜백 포함), `e2e.csv`, `bounds_report.md` 존재 |
| D | `arrival_model.yaml` (모든 체인 토픽 포함), `rmw_sensitivity.md` 존재 |
| Export | 호환성 체크 FAIL 항목 0개 (WARN은 허용, 사용자 확인 조건) |

### 6.2 Stage E 입력 품질 기준

| 항목 | 기준 |
|------|------|
| 태스크 C_wc 정밀도 | 샘플 수 ≥ 1,000, confidence ≥ medium |
| E2E 마진 | MARGINAL/VIOLATED 체인은 반드시 모델체킹 대상으로 표시 |
| arrival T_min | T_min < trigger period 이면 WARN 표시 |
| RMW 일관성 | tasks.yaml과 arrival_model.yaml의 RMW가 동일해야 함 |

## MVP Readiness Implementation Note

The current MVP implements the Stage E evidence package gate around `readiness_result.json` and `evidence_index.json`.
The gate covers artifact presence, approved chain coverage, QoS coverage, verification properties, arrival models, positive WCET values, bound kind separation, RMW consistency, low sample-count warnings, sample trace warnings, and manual override provenance.

Live trace execution, complete RMW sensitivity comparison, and full response-time analysis remain extension points.
The MVP accepts imported or sample evidence as long as provenance and uncertainty are explicit and WARN conditions are acknowledged before export.
