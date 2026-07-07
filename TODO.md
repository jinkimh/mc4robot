# MC4ROS2 TODO

이 TODO는 `NEW_MC4ROS2_REQUIREMENTS_KO.md`를 확정 요구사항으로 보고, 첫
제품을 Stage E-ready evidence bundle 생성까지 구현하기 위한 작업 목록이다.

## 0. 기준 결정

- [x] 제품 범위를 로컬 ROS2 formal-verification preparation workbench로 확정
- [x] Stage A-D와 Readiness Gate를 첫 제품 범위로 확정
- [x] Stage E model checking과 Stage F repair loop를 후속 범위로 분리
- [x] readiness, provenance, uncertainty를 제품 핵심으로 확정
- [x] empirical estimate와 analytical upper bound를 구분하는 artifact contract
  확정

## 1. Artifact Contract 확정

- [ ] `graph.json` schema 정의
- [ ] `chains.yaml` schema 정의
- [ ] `qos_contract.yaml` schema 정의
- [ ] `verification_contract.yaml` schema 정의
- [ ] `scenario_meta.json` schema 정의
- [ ] `tasks.yaml` schema 정의
- [ ] `e2e.csv` column contract 정의
- [ ] `timing_bounds.yaml` schema 정의
- [ ] `bounds_report.md` template 정의
- [ ] `arrival_model.yaml` schema 정의
- [ ] `rmw_sensitivity.md` template 정의
- [ ] `readiness_result.json` schema 정의
- [ ] `evidence_index.json` schema 정의
- [ ] `pipeline_summary.md` template 정의
- [ ] `stage_e_input.zip` manifest 정의

## 2. Backend Foundation

- [ ] session 저장 구조 설계
- [ ] artifact registry 구현
- [ ] artifact version/history 모델 구현
- [ ] provenance record 모델 구현
- [ ] uncertainty flag 모델 구현
- [ ] user approval/acknowledgement 모델 구현
- [ ] command execution log 모델 구현
- [ ] local project import API 구현
- [ ] read-only workspace 접근 원칙 검증

## 3. Stage A: Discovery And Contract

- [ ] ROS2 workspace/package import 구현
- [ ] package metadata parser 구현
- [ ] launch file discovery 구현
- [ ] source-level node/topic/service/timer discovery 구현
- [ ] QoS declaration discovery 구현
- [ ] callback group/executor discovery 구현
- [ ] optional runtime ROS2 CLI discovery 구현
- [ ] static/runtime conflict detection 구현
- [ ] `graph.json` 생성 구현
- [ ] graph field-level provenance 연결
- [ ] RT-critical chain 후보 생성 구현
- [ ] chain approval/edit flow 구현
- [ ] `chains.yaml` 생성 구현
- [ ] `qos_contract.yaml` 생성 및 override tracking 구현
- [ ] `verification_contract.yaml` 생성 및 approval tracking 구현

## 4. Stage B: Trace Evidence Input

- [ ] imported trace 등록 flow 구현
- [ ] sample trace 등록 flow 구현
- [ ] scenario metadata 모델 구현
- [ ] trace coverage check 초안 구현
- [ ] partial scenario failure 표현 구현
- [ ] `scenario_meta.json` 생성 구현
- [ ] live `ros2_tracing` 실행은 MVP 이후 작업으로 feature flag 처리

## 5. Stage C: Timing Evidence And Bounds

- [ ] trace reducer interface 정의
- [ ] `tracetools_analysis` 기반 reducer adapter 초안 구현
- [ ] callback duration p50/p99/p99.9 계산 구현
- [ ] observed worst 계산 구현
- [ ] sample count/confidence 계산 구현
- [ ] chain E2E latency 계산 구현
- [ ] deadline margin 계산 구현
- [ ] `tasks.yaml` 생성 구현
- [ ] `e2e.csv` 생성 구현
- [ ] bound policy 모델 구현
- [ ] `observed_percentile`, `observed_worst`, `estimated_wcet`,
  `analytical_upper_bound`, `user_override` 구분 구현
- [ ] `timing_bounds.yaml` 생성 구현
- [ ] empirical estimate가 analytical bound로 오표기되지 않는 검증 구현
- [ ] `bounds_report.md` 생성 구현

## 6. Stage D: Communication Evidence

- [ ] `arrival_model.yaml` schema와 source separation 구현
- [ ] observed application traffic source 표현 구현
- [ ] bag playback/synthetic load source 표현 구현
- [ ] `performance_test` calibration source 표현 구현
- [ ] RMW/QoS calibration evidence와 application arrival evidence 분리 검증
- [ ] `rmw_sensitivity.md` placeholder/template 구현
- [ ] full RMW sensitivity execution은 MVP 이후 작업으로 feature flag 처리

## 7. Readiness Gate

- [x] readiness check engine 구현
- [x] artifact existence checks 구현
- [x] chain deadline checks 구현
- [x] chain/task/topic cross-artifact consistency checks 구현
- [x] RMW consistency checks 구현
- [x] executor/callback group consistency checks 구현
- [ ] trace coverage checks 구현
- [x] sample count/confidence warning checks 구현
- [ ] manual override listing 구현
- [x] uncertainty acknowledgement checks 구현
- [ ] stale artifact checks 구현
- [ ] partial failure export summary checks 구현
- [x] FAIL blocks export 정책 구현
- [x] WARN requires acknowledgement 정책 구현
- [x] `readiness_result.json` 생성 구현

## 8. Evidence Index And Export

- [x] artifact field to provenance lookup 구현
- [ ] command/tool version/source reference 수집 구현
- [x] `evidence_index.json` 생성 구현
- [x] `pipeline_summary.md` 생성 구현
- [ ] `stage_e_input.zip` manifest validation 구현
- [x] readiness gate 통과 시 export 구현
- [ ] export history 저장 구현

## 9. Frontend Product Surface

- [ ] project import 화면 구현
- [ ] session dashboard 구현
- [ ] graph viewer 구현
- [ ] chain approval/editor 구현
- [ ] QoS contract viewer/editor 구현
- [ ] verification contract viewer/editor 구현
- [ ] trace evidence input 화면 구현
- [ ] timing evidence viewer 구현
- [ ] timing bounds viewer 구현
- [ ] uncertainty review 화면 구현
- [ ] provenance drill-down UI 구현
- [ ] readiness dashboard 구현
- [ ] WARN acknowledgement UI 구현
- [ ] export screen 구현

## 10. Testing And Validation

- [ ] artifact schema validation tests 작성
- [ ] discovery parser unit tests 작성
- [ ] static/runtime conflict tests 작성
- [ ] chain approval contract tests 작성
- [ ] timing reducer tests 작성
- [ ] bound kind safety tests 작성
- [ ] uncertainty flag aggregation tests 작성
- [x] readiness gate PASS/FAIL/WARN tests 작성
- [ ] export manifest tests 작성
- [ ] frontend artifact viewer tests 작성
- [x] end-to-end MVP fixture test 작성

## 11. Research/Business Validation

- [ ] manual ROS2-to-model-checker preparation workflow baseline 정의
- [ ] MC4ROS2 workflow와 manual workflow 비교 평가 설계
- [ ] case study용 ROS2 project 2개 이상 선정
- [ ] readiness gate가 발견한 문제 유형 catalog 작성
- [ ] uncertainty/provenance taxonomy 평가 기준 정의
- [ ] safety-critical robotics 팀 인터뷰 질문지 작성
- [ ] enterprise/on-prem wedge 검증용 데모 시나리오 작성

## 12. Explicitly Deferred

- [ ] live `ros2_tracing` orchestration hardening
- [ ] full response-time analysis implementation
- [ ] full RMW sensitivity experiment runner
- [ ] UPPAAL/TChecker model generation
- [ ] downstream model checking execution
- [ ] counterexample replay
- [ ] ROS2 workspace patch generation
- [ ] cloud or remote-machine management
