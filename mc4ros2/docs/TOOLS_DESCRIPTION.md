# MC4ROS2 tools/ 디렉터리 도구 설명서

> 생성일: 2026-02-20
> 대상: `tools/` 하위 3개 도구 모음 (`performance_test`, `ros2_tracing`, `tracetools_analysis`)

---

## 목차

1. [performance_test](#1-performance_test)
   - 1.1 [performance_test (실행 바이너리)](#11-performance_test-실행-바이너리)
   - 1.2 [performance_report](#12-performance_report)
   - 1.3 [plotter](#13-plotter)
2. [ros2_tracing](#2-ros2_tracing)
   - 2.1 [tracetools (C 라이브러리)](#21-tracetools-c-라이브러리)
   - 2.2 [tracetools_trace](#22-tracetools_trace)
   - 2.3 [tracetools_launch](#23-tracetools_launch)
   - 2.4 [ros2trace (CLI)](#24-ros2trace-cli)
   - 2.5 [tracetools_read](#25-tracetools_read)
   - 2.6 [lttngpy](#26-lttngpy)
3. [tracetools_analysis](#3-tracetools_analysis)
   - 3.1 [tracetools_analysis (Python 라이브러리)](#31-tracetools_analysis-python-라이브러리)
   - 3.2 [ros2trace_analysis (CLI)](#32-ros2trace_analysis-cli)
4. [도구 간 데이터 흐름](#4-도구-간-데이터-흐름)

---

## 1. performance_test

**위치**: `tools/performance_test/`
**목적**: ROS 2 및 다양한 DDS 미들웨어(RMW) 구현체의 통신 성능을 정량적으로 측정·비교하는 벤치마크 도구 모음.

### 1.1 performance_test (실행 바이너리)

**패키지 경로**: `tools/performance_test/performance_test/`
**언어**: C++
**빌드 방식**: colcon / CMake

#### 무엇을 하는가

하나의 프로세스 내부(intra-process) 또는 두 개의 독립된 프로세스(inter-process)에서 Publisher-Subscriber 쌍을 생성하고, 지정한 시간 동안 메시지를 전송한 뒤 **레이턴시(latency)**, **처리량(throughput)**, **패킷 손실(packet loss)**, **CPU/메모리 사용량**을 측정한다.

지원하는 통신 플러그인(communicator):
- `rclcpp-single-threaded-executor`, `rclcpp-static-single-threaded-executor` (ROS 2 기본)
- Fast DDS, CycloneDDS, Connext DDS, OpenDDS, Iceoryx 등

#### 입력 (CLI 파라미터)

| 파라미터 | 설명 | 예시 |
|---|---|---|
| `-c` / `--communicator` | 사용할 통신 미들웨어 | `rclcpp-single-threaded-executor` |
| `-m` / `--msg` | 메시지 타입 | `Array1k`, `Array16k`, `PointCloud512k` |
| `-r` / `--rate` | 발행 주기 (Hz) | `100` |
| `-p` / `--pubs` | Publisher 수 | `1` |
| `-s` / `--subs` | Subscriber 수 | `1` |
| `--reliability` | QoS 신뢰성 | `RELIABLE` / `BEST_EFFORT` |
| `--durability` | QoS 내구성 | `VOLATILE` / `TRANSIENT_LOCAL` |
| `--history` | QoS 이력 정책 | `KEEP_LAST` / `KEEP_ALL` |
| `--history-depth` | 큐 깊이 | `16` |
| `--max-runtime` | 최대 실험 시간 (초) | `30` |
| `--ignore` | 초기 안정화 무시 시간 (초) | `5` |
| `--logfile` | 결과 저장 파일 경로 (JSON) | `result.json` |
| `--shared-memory` | Iceoryx 공유 메모리 전송 | 플래그 |
| `--loaned-samples` | Zero-copy loaned samples | 플래그 |
| `-e` / `--execution-strategy` | 실행 전략 | `INTER_THREAD` / `INTRA_THREAD` |
| `--use-rt-prio` | 실시간 스케줄러 우선순위 | `0` |
| `--use-rt-cpus` | 실시간 CPU 마스크 | `0` |
| `--roundtrip-mode` | 라운드트립 측정 모드 | `MAIN` / `RELAY` / `NONE` |

#### 출력 (JSON 로그 파일)

매 측정 주기마다 아래 지표를 `analysis_results` 배열에 기록한다.

```json
{
  "experiment_id": "uuid4",
  "communicator": "rclcpp-single-threaded-executor",
  "msg": "Array1k",
  "rate": 100,
  "analysis_results": [
    {
      "experiment_start": 1234567890,
      "T_loop": 1.0,
      "received": 100,
      "sent": 100,
      "lost": 0,
      "relative_loss": 0.0,
      "data_received": 102400,
      "latency_min": 0.000123,
      "latency_max": 0.000456,
      "latency_mean": 0.000234,
      "latency_variance": 1.23e-8,
      "latency_M2": ...,
      "cpu_info_cpu_usage": 5.2,
      "sys_tracker_ru_maxrss": 12345
    }
  ]
}
```

#### 측정 지표

| 지표 | 단위 | 설명 |
|---|---|---|
| `latency_min` | 초 (s) | 측정 구간 내 최소 end-to-end 레이턴시 |
| `latency_max` | 초 (s) | 측정 구간 내 최대 레이턴시 |
| `latency_mean` | 초 (s) | 평균 레이턴시 (Welford online algorithm) |
| `latency_variance` | s² | 레이턴시 분산 (Welford 알고리즘) |
| `latency_M2` | s² | Welford M2 값 (분산 계산 중간값) |
| `received` | 개 | 수신된 메시지 수 |
| `sent` | 개 | 전송된 메시지 수 |
| `lost` | 개 | 손실된 메시지 수 |
| `relative_loss` | - | `lost / sent` 비율 |
| `data_received` | 바이트 | 총 수신 데이터 크기 |
| `cpu_usage` | % | 전체 프로세스 CPU 사용률 |
| `ru_maxrss` | KB | 최대 상주 메모리 세트 크기 |
| `ru_utime` | 초 | User space CPU 시간 |
| `ru_stime` | 초 | Kernel space CPU 시간 |
| `ru_nvcsw` | 회 | 자발적 컨텍스트 스위치 횟수 |
| `ru_nivcsw` | 회 | 비자발적 컨텍스트 스위치 횟수 |

> 레이턴시 측정 방식: Publisher가 메시지 헤더에 타임스탬프를 기록 → Subscriber가 수신 시각과 비교 → 차이를 나노초 단위로 계산 후 통계 처리

---

### 1.2 performance_report

**패키지 경로**: `tools/performance_test/performance_report/`
**언어**: Python
**주요 모듈**: `run_experiment.py`, `generate_plots.py`, `generate_report.py`, `logs.py`, `figures.py`, `utils.py`, `qos.py`

#### 무엇을 하는가

`performance_test` 바이너리의 실험을 **YAML 설정 파일 기반으로 배치(batch) 실행**하고, 수집된 JSON 로그를 **pandas DataFrame으로 파싱**하여 **HTML/Markdown 리포트**와 **Bokeh 인터랙티브 그래프**를 자동 생성한다.

세 개의 서브 커맨드로 구성된다:

| 명령 | 역할 |
|---|---|
| `ros2 run performance_report run_experiment` | YAML 설정으로 실험 배치 실행 |
| `ros2 run performance_report generate_plots` | 실험 결과 시각화 |
| `ros2 run performance_report generate_report` | HTML/MD 리포트 생성 |

MC4ROS2 Real Evidence preflight는 Stage D 실측 실행 전에
`performance_report` 실행 가능 여부를 확인한다. Docker 기본 이미지처럼
이 패키지가 설치되지 않은 환경에서는 실측 실행을 시작하지 않고 preflight
오류를 반환한다.

#### 입력

**실험 설정 YAML** (`cfg/runner/run_one_experiment.yaml`):

```yaml
experiments:
  - com_mean: rclcpp-single-threaded-executor
    process_configuration: INTRA_PROCESS   # or INTER_PROCESS
    execution_strategy: INTER_THREAD
    sample_transport: BY_COPY              # or SHARED_MEMORY, LOANED_SAMPLES
    msg: Array16k
    pubs: 1
    subs: 1
    rate: 100
    reliability: RELIABLE
    durability: VOLATILE
    history: KEEP_LAST
    history_depth: 16
    max_runtime: 30
    ignore_seconds: 5
```

여러 값을 리스트로 지정하면 **카테시안 곱(Cartesian Product)** 으로 모든 조합 실험이 자동 수행된다:
```yaml
msg: [Array1k, Array16k, Array512k]
rate: [10, 100, 1000]
```

**리포트 설정 YAML** (`cfg/reporter/report_one_experiment.yaml`): 데이터셋, 그래프 유형, 출력 템플릿 정의.

#### 출력

- **JSON 로그 파일**: `{output_dir}/{test_name}/{experiment_config}.json`
- **그래프**: Bokeh HTML 임베드 (시계열, 박스-위스커, 카테고리형)
- **리포트**: Jinja2 템플릿 기반 `.html` 또는 `.md` 파일

#### 측정 지표 (분석 대상)

| 지표 | 단위 | 그래프 유형 |
|---|---|---|
| `latency_min_ms` / `_us` | ms / μs | 시계열, 박스-위스커 |
| `latency_max_ms` / `_us` | ms / μs | 시계열, 박스-위스커 |
| `latency_mean_ms` / `_us` | ms / μs | 시계열, 박스-위스커, 카테고리 비교 |
| `latency_variance_ms` / `_us` | ms² / μs² | 시계열 |
| `cpu_usage_percent` | % | 시계열 |
| `ru_maxrss_mb` | MB | 시계열 |

박스-위스커 차트의 경우:
- **박스**: 평균 ± 표준편차
- **위스커**: 전체 구간 최솟값/최댓값
- 복합 분산 계산: `_combined_variance()` - 다중 실험 결과를 합산할 때 Welford M2 기반 통합 분산 계산

---

### 1.3 plotter

**패키지 경로**: `tools/performance_test/plotter/`
**언어**: Python
**설명**: `performance_report`에서 사용하는 Bokeh 기반 플로팅 유틸리티. 독립적으로도 사용 가능하며, CSV/JSON 로그에서 그래프를 생성한다.

---

## 2. ros2_tracing

**위치**: `tools/ros2_tracing/`
**목적**: ROS 2 시스템의 런타임 동작을 **LTTng(Linux Trace Toolkit next generation)** 를 통해 저오버헤드로 기록하는 계측(instrumentation) 및 추적(tracing) 프레임워크.

> 논문: *"ros2_tracing: Multipurpose Low-Overhead Framework for Real-Time Tracing of ROS 2"*, IEEE RA-L 2022
> LTTng 오버헤드: 트레이스포인트당 평균 **158 ns** (타 트레이서 대비 최저 수준)

### 2.1 tracetools (C 라이브러리)

**패키지 경로**: `tools/ros2_tracing/tracetools/`
**언어**: C (헤더 `tracetools.h`)
**품질 수준**: ROS 2 Quality Level 1

#### 무엇을 하는가

ROS 2 코어 패키지(rcl, rclcpp)에 LTTng 유저스페이스 트레이스포인트를 삽입하는 **계측 라이브러리**. 모든 트레이스포인트는 LTTng가 비활성화되어 있을 때 사실상 no-op이 된다.

#### 트레이스포인트 목록 (주요)

**초기화 이벤트** (시스템 구조 파악용):

| 트레이스포인트 | 기록 내용 |
|---|---|
| `rcl_init` | 프로세스 초기화, `rcl_context_t` 핸들, tracetools 버전 |
| `rcl_node_init` | 노드 생성: `rcl_node_t` ↔ `rmw_node_t` 핸들 연결, 노드 이름/네임스페이스 |
| `rmw_publisher_init` | RMW Publisher 초기화: `rmw_publisher_t` ↔ DDS GID 연결 |
| `rcl_publisher_init` | Publisher 초기화: `rcl_publisher_t` ↔ `rcl_node_t` ↔ `rmw_publisher_t`, 토픽명, 큐 깊이 |
| `rmw_subscription_init` | RMW Subscription ↔ DDS GID 연결 |
| `rcl_subscription_init` | Subscription ↔ 노드 ↔ RMW, 토픽명, 큐 깊이 |
| `rclcpp_subscription_init` | rclcpp Subscription 객체 ↔ rcl 핸들 연결 |
| `rclcpp_subscription_callback_added` | Subscription ↔ Callback 객체 연결 |
| `rcl_timer_init` | 타이머 초기화: 주기(nanoseconds) |
| `rclcpp_timer_callback_added` | 타이머 ↔ Callback 연결 |
| `rclcpp_timer_link_node` | 타이머 ↔ 노드 연결 |
| `rclcpp_callback_register` | Callback 객체 ↔ 함수 심볼(demangle된 이름) |
| `rcl_service_init` | Service 초기화: 서비스명, 핸들 연결 |
| `rcl_client_init` | Client 초기화 |
| `rcl_lifecycle_state_machine_init` | Lifecycle 상태 머신 ↔ 노드 연결 |

**런타임 이벤트** (실행 타이밍 추적용):

| 트레이스포인트 | 기록 내용 |
|---|---|
| `rclcpp_publish` | rclcpp 레이어 발행: 메시지 포인터 |
| `rcl_publish` | rcl 레이어 발행: Publisher 핸들 + 메시지 포인터 |
| `rmw_publish` | rmw 레이어 발행: 메시지 포인터 + **소스 타임스탬프** |
| `rmw_take` | rmw 수신: Subscription 핸들 + 메시지 + **소스 타임스탬프** + 수신 성공 여부 |
| `rcl_take` | rcl 수신: 메시지 포인터 |
| `rclcpp_take` | rclcpp 수신: 메시지 포인터 |
| `callback_start` | 콜백 시작: 콜백 객체 포인터 + intra-process 여부 |
| `callback_end` | 콜백 종료: 콜백 객체 포인터 |
| `rclcpp_executor_get_next_ready` | Executor: 다음 실행 가능 항목 탐색 시작 시각 |
| `rclcpp_executor_wait_for_work` | Executor: 작업 대기 시작 + 타임아웃 값 |
| `rclcpp_executor_execute` | Executor: 실행 시작 (타이머/Subscription) |
| `rcl_lifecycle_transition` | Lifecycle 상태 전이: 시작 상태 → 목표 상태 |
| `rmw_take_request` | Service 요청 수신: 클라이언트 GID, 시퀀스 번호 |
| `rmw_send_response` | Service 응답 전송: 시퀀스 번호, 소스 타임스탬프 |
| `rclcpp_ring_buffer_enqueue` | 링 버퍼 삽입: 인덱스, 크기, 오버라이트 여부 |
| `rclcpp_ring_buffer_dequeue` | 링 버퍼 추출 |

#### 입력 / 출력

- **입력**: 없음 (ROS 2 런타임에서 자동 호출되는 매크로)
- **출력**: LTTng CTF (Common Trace Format) 바이너리 스트림 → 트레이스 디렉터리에 저장

#### 비활성화 방법

```bash
# 런타임 비활성화
export TRACETOOLS_RUNTIME_DISABLE=1

# 빌드 시 완전 제거
colcon build --cmake-args -DTRACETOOLS_DISABLED=ON

# 트레이스포인트만 제거 (instrumentation 유지)
colcon build --packages-select tracetools --cmake-args -DTRACETOOLS_TRACEPOINTS_EXCLUDED=ON
```

---

### 2.2 tracetools_trace

**패키지 경로**: `tools/ros2_tracing/tracetools_trace/`
**언어**: Python

#### 무엇을 하는가

LTTng 세션을 **프로그래밍 방식으로 구성하고 제어**하는 Python API. `tracetools_trace/tools/` 내부에 세션 생성, 이벤트 활성화, 시작/중지/스냅샷 등 LTTng 제어 함수를 제공한다.

#### 트레이싱 모드

| 모드 | 설명 |
|---|---|
| **Normal** | 트레이스 데이터를 디스크에 실시간 기록 |
| **Snapshot** | 메모리 링 버퍼에 보관, 요청 시에만 디스크 기록 ("블랙박스" 모드) |
| **Dual session** | 초기화 이벤트(Snapshot) + 런타임 이벤트(Normal) 두 세션 병렬 운영 |

#### 출력 경로 결정 로직

```
ROS_TRACE_DIR 환경변수 설정 → 해당 경로 사용
아니면 → $ROS_HOME/tracing/ (기본값: ~/.ros/tracing/)
```

---

### 2.3 tracetools_launch

**패키지 경로**: `tools/ros2_tracing/tracetools_launch/`
**언어**: Python

#### 무엇을 하는가

ROS 2 launch 파일에서 `Trace` 액션을 통해 **노드 시작 전에 자동으로 트레이싱을 활성화**하는 launch 통합 모듈. 애플리케이션 종료 시 자동 중지.

#### 사용 방법

```python
from tracetools_launch.action import Trace
from launch_ros.actions import Node

def generate_launch_description():
    return LaunchDescription([
        Trace(
            session_name='my_trace',
            events_ust=['ros2:*'],   # ROS 2 userspace 이벤트
            events_kernel=[],
            snapshot_mode=False,
        ),
        Node(package='my_pkg', executable='my_node'),
    ])
```

#### 입력 파라미터

| 파라미터 | 설명 |
|---|---|
| `session_name` | LTTng 세션 이름 |
| `events_ust` | 활성화할 userspace 트레이스포인트 목록 |
| `events_kernel` | 활성화할 커널 트레이스포인트 목록 |
| `base_path` | 트레이스 저장 경로 |
| `snapshot_mode` | 스냅샷 모드 여부 |

---

### 2.4 ros2trace (CLI)

**패키지 경로**: `tools/ros2_tracing/ros2trace/`
**언어**: Python (`ros2cli` 플러그인)

#### 무엇을 하는가

`ros2 trace` 명령어를 통해 LTTng 세션을 **커맨드라인에서 직접 제어**한다.

#### 사용법

```bash
# 기본 (인터랙티브): 모든 ROS 2 트레이스포인트 활성화
ros2 trace

# 비인터랙티브 세션 제어
ros2 trace start my_session [--snapshot-mode] [--dual-session]
ros2 trace pause my_session
ros2 trace resume my_session
ros2 trace stop my_session
ros2 trace record_snapshot my_session   # 스냅샷 저장

# 옵션
ros2 trace -u ros2:rclcpp_publish ros2:callback_start  # 특정 이벤트만
ros2 trace -k sched_switch                              # 커널 이벤트
ros2 trace --syscalls                                   # 시스템 콜
```

#### 출력

`~/.ros/tracing/session-YYYYMMDDHHMMSS/` 디렉터리에 CTF 형식 트레이스 파일 생성.

---

### 2.5 tracetools_read

**패키지 경로**: `tools/ros2_tracing/tracetools_read/`
**언어**: Python

#### 무엇을 하는가

CTF 형식의 LTTng 트레이스 파일을 읽어 Python 딕셔너리 이벤트 스트림으로 변환하는 **저수준 파싱 라이브러리**. `tracetools_analysis`의 입력으로 사용된다.

- `get_field(event, field_name)`: 이벤트 딕셔너리에서 필드 추출
- Babeltrace2 Python 바인딩 기반

---

### 2.6 lttngpy

**패키지 경로**: `tools/ros2_tracing/lttngpy/`
**언어**: Python + C++ (`pybind11`)

#### 무엇을 하는가

`liblttng-ctl` C 라이브러리에 대한 Python 바인딩을 제공한다. `tracetools_trace`가 내부적으로 사용하여 LTTng 세션을 프로그래밍 방식으로 생성·제어한다.

---

## 3. tracetools_analysis

**위치**: `tools/tracetools_analysis/`
**목적**: `ros2_tracing`으로 수집된 LTTng 트레이스 데이터를 **pandas DataFrame 기반 데이터 모델로 변환하고 분석**하는 Python 라이브러리.

### 3.1 tracetools_analysis (Python 라이브러리)

**패키지 경로**: `tools/tracetools_analysis/tracetools_analysis/`

#### 아키텍처

```
LTTng CTF 트레이스 파일
        ↓
  [loading] load_file()         ← CTF 파싱 (babeltrace2)
        ↓
  변환된 중간 파일 (.pickle/.parquet)  ← 재사용 가능한 빠른 포맷
        ↓
  [processor] Processor          ← 이벤트 스트림 처리
    ├── Ros2Handler               ← ROS 2 이벤트 처리
    ├── CpuTimeHandler            ← CPU 시간 이벤트 처리
    ├── MemoryUsageHandler        ← 메모리 이벤트 처리
    └── ProfileHandler            ← 프로파일 이벤트 처리
        ↓
  [data_model] DataModel         ← 분석 결과 저장
    ├── Ros2DataModel             ← ROS 2 객체/이벤트 테이블
    ├── CpuTimeDataModel          ← CPU 사용 시간 테이블
    └── MemoryUsageDataModel      ← 메모리 사용량 테이블
        ↓
  [utils] DataModelUtil          ← 고수준 분석 API
    ├── Ros2DataModelUtil         ← 콜백 분석, 토픽 추적 등
    ├── CpuTimeDataModelUtil      ← 스레드별 CPU 시간
    └── MemoryUsageDataModelUtil  ← 메모리 추세
```

#### 입력

```python
from tracetools_analysis.loading import load_file

# 트레이스 디렉터리 또는 변환된 캐시 파일
events = load_file('/path/to/trace_directory')
# 또는
events = load_file('/path/to/converted_trace.pickle')
```

CTF 파일은 읽기 속도가 느리므로 첫 로드 시 자동으로 빠른 중간 포맷으로 변환(`conversion/ctf.py`). 변환된 파일은 재사용 가능하며 `--force-conversion`으로 강제 재생성.

#### 처리 파이프라인

```python
from tracetools_analysis.processor import Processor
from tracetools_analysis.processor.ros2 import Ros2Handler
from tracetools_analysis.processor.cpu_time import CpuTimeHandler

ros2_handler = Ros2Handler()
cpu_handler = CpuTimeHandler()
Processor(ros2_handler, cpu_handler).process(events)
```

**Ros2Handler**가 처리하는 트레이스포인트:

| 트레이스포인트 | 데이터 모델 업데이트 |
|---|---|
| `rcl_init` | `contexts` 테이블 추가 (PID, 버전) |
| `rcl_node_init` | `nodes` 테이블 추가 (핸들, TID, 이름, 네임스페이스) |
| `rcl_publisher_init` | `rcl_publishers` 테이블 추가 (토픽명, 큐 깊이) |
| `rcl_subscription_init` | `rcl_subscriptions` 테이블 추가 |
| `rcl_timer_init` | `timers` 테이블 추가 (주기) |
| `rclcpp_callback_register` | `callback_symbols` 테이블 추가 (함수 심볼) |
| `callback_start` + `callback_end` | `callback_instances` 추가 (시작 시각 + **지속 시간**) |
| `rclcpp_publish` / `rcl_publish` / `rmw_publish` | 각 레이어 publish 이벤트 테이블 추가 |
| `rmw_take` / `rcl_take` / `rclcpp_take` | 각 레이어 take 이벤트 테이블 추가 |
| `rcl_lifecycle_transition` | `lifecycle_transitions` 추가 |

#### Ros2DataModel 테이블 구조

**객체 테이블** (초기화 시 1회 기록):

| 테이블 | 인덱스 | 주요 컬럼 |
|---|---|---|
| `contexts` | `context_handle` | `pid`, `timestamp`, `version` |
| `nodes` | `node_handle` | `tid`, `rmw_handle`, `name`, `namespace` |
| `rcl_publishers` | `publisher_handle` | `node_handle`, `topic_name`, `depth` |
| `rcl_subscriptions` | `subscription_handle` | `node_handle`, `topic_name`, `depth` |
| `timers` | `timer_handle` | `period` (ns), `tid` |
| `timer_node_links` | `timer_handle` | `node_handle` |
| `callback_objects` | `reference` | `callback_object` |
| `callback_symbols` | `callback_object` | `symbol` (함수명) |

**이벤트 테이블** (런타임 다수 기록):

| 테이블 | 주요 컬럼 |
|---|---|
| `callback_instances` | `callback_object`, `timestamp` (ns), `duration` (ns), `intra_process` |
| `rclcpp_publish_instances` | `timestamp`, `message` |
| `rcl_publish_instances` | `publisher_handle`, `timestamp`, `message` |
| `rmw_publish_instances` | `timestamp`, `message` |
| `rmw_take_instances` | `subscription_handle`, `timestamp`, `source_timestamp`, `taken` |
| `lifecycle_transitions` | `state_machine_handle`, `start_label`, `goal_label`, `timestamp` |

#### 고수준 분석 API (Ros2DataModelUtil)

```python
from tracetools_analysis.utils.ros2 import Ros2DataModelUtil

ros2_util = Ros2DataModelUtil(ros2_handler.data)
```

| 메서드 | 반환값 | 설명 |
|---|---|---|
| `get_callback_symbols()` | `{callback_obj: str}` | 콜백 객체 → 함수명 매핑 |
| `get_callback_durations(callback_obj)` | DataFrame | 콜백 실행 시간 목록 (timestamp, duration) |
| `get_callback_owner_info(callback_obj)` | `str` | 콜백 소유자 정보 (노드명, 토픽명, 타이머 주기 등) |
| `get_rcl_publish_instances(topic_name)` | DataFrame | 특정 토픽의 발행 이벤트 |
| `get_publish_instances()` | DataFrame | 전체 발행 이벤트 (rclcpp/rcl/rmw 계층 포함) |
| `get_take_instances()` | DataFrame | 전체 수신 이벤트 |
| `get_tids()` | `[str]` | 노드들의 TID 목록 |
| `get_node_tid_from_name(name)` | `int` | 노드명 → TID |
| `get_lifecycle_node_state_intervals()` | `{handle: DataFrame}` | Lifecycle 노드 상태 구간 |

**콜백 지속 시간 계산 방식**:
- `callback_start` 이벤트 수신 → 임시 버퍼에 저장
- `callback_end` 이벤트 수신 → 버퍼에서 매칭하여 `duration = end.timestamp - start.timestamp` (나노초)

#### CPU 시간 분석 (CpuTimeDataModelUtil)

```python
from tracetools_analysis.utils.cpu_time import CpuTimeDataModelUtil
cpu_util = CpuTimeDataModelUtil(cpu_handler.data)
time_per_thread = cpu_util.get_time_per_thread()
```

- 커널 스케줄러 이벤트(`sched_switch`)를 파싱하여 스레드별 CPU 점유 시간 계산
- 출력: `{tid: total_cpu_ns}` 딕셔너리

#### 제공되는 Jupyter Notebook 예제

`tracetools_analysis/analysis/` 경로:
- `callback_durations.ipynb`: 콜백 실행 시간 분포 분석
- `memory_usage.ipynb`: 노드별 메모리 사용량 추세
- `executor.ipynb`: Executor 대기/실행 패턴 분석

---

### 3.2 ros2trace_analysis (CLI)

**패키지 경로**: `tools/tracetools_analysis/ros2trace_analysis/`
**언어**: Python (`ros2cli` 플러그인)

#### 무엇을 하는가

`ros2 trace-analysis` 명령어로 트레이스를 커맨드라인에서 처리한다.

```bash
# 트레이스 처리 → 원시 데이터 모델 출력
ros2 trace-analysis process /path/to/trace/directory

# 강제 재변환
ros2 trace-analysis process /path/to/trace --force-conversion
```

#### 출력

pandas DataFrame을 콘솔에 출력 (사람이 읽을 수 있는 원시 데이터 확인용). 실제 분석은 Jupyter Notebook에서 `tracetools_analysis` 라이브러리를 직접 사용하는 것을 권장.

---

## 4. 도구 간 데이터 흐름

### 4.1 성능 측정 파이프라인

```
YAML 실험 설정
      │
      ▼
performance_report run_experiment
      │  YAML 파싱 → 카테시안 곱 → 실험 목록 생성
      │
      ▼
performance_test 바이너리 (C++)
      │  Publisher/Subscriber 실행
      │  레이턴시 측정 (Welford online algorithm)
      │  CPU/메모리 사용량 측정 (getrusage)
      │
      ▼
JSON 로그 파일 (experiments/*.json)
      │
      ├──▶ performance_report generate_plots
      │           │  pandas DataFrame 파싱
      │           │  bokeh 시각화
      │           ▼
      │       HTML 그래프
      │
      └──▶ performance_report generate_report
                  │  Jinja2 템플릿 렌더링
                  ▼
              HTML/MD 리포트
```

### 4.2 추적 분석 파이프라인

```
ROS 2 애플리케이션 실행
      │
      │  (tracetools 라이브러리 → LTTng 트레이스포인트 호출)
      │
      ▼
tracetools_launch Trace 액션 / ros2 trace CLI
      │  LTTng 세션 구성 및 시작
      │
      ▼
LTTng CTF 트레이스 파일 (~/.ros/tracing/session-*)
      │
      ▼
tracetools_analysis loading.load_file()
      │  CTF 파싱 (babeltrace2) → 중간 파일 변환 (캐시)
      │
      ▼
Processor(Ros2Handler, CpuTimeHandler).process(events)
      │  이벤트 스트림 순회
      │  각 트레이스포인트 → DataModel 업데이트
      │
      ▼
Ros2DataModel (pandas DataFrame 집합)
      │
      ▼
Ros2DataModelUtil
      │  get_callback_durations() → WCET 분석
      │  get_publish_instances()  → 메시지 흐름 추적
      │  get_lifecycle_node_state_intervals() → 상태 분석
      │
      ▼
Jupyter Notebook / 사용자 정의 스크립트
      │  Bokeh / Matplotlib 시각화
      ▼
분석 결과 및 그래프
```

### 4.3 MC4ROS2 파이프라인에서의 역할

| MC4ROS2 단계 | 사용 도구 | 역할 |
|---|---|---|
| **Stage B** (LTTng 추적) | `ros2_tracing` | ROS 2 노드 실행 중 트레이스 수집 |
| **Stage C** (WCET 바운딩) | `tracetools_analysis` | 콜백 실행 시간 분포에서 최악 실행 시간 추출 |
| **Stage D** (성능 보정) | `performance_test` | 다양한 QoS/부하 조건에서 레이턴시 측정 실험 |

### 4.4 Real Evidence preflight 체크

MC4ROS2 웹 파이프라인은 sample/demo seed와 실제 측정값을 구분한다. 실제
evidence 실행을 요청할 때 backend preflight가 다음 도구를 확인한다.

| 확인 대상 | 사용 단계 | 실패 시 동작 |
|---|---|---|
| `ros2` CLI | A/B 런타임 discovery와 tracing 실행 | 실측 실행 차단 |
| `lttng` CLI | B LTTng trace session | 실측 실행 차단 |
| `babeltrace2` CLI | CTF trace 읽기 | 실측 실행 차단 |
| Python `tracetools_analysis` import | C trace reduction | 실측 실행 차단 |
| `ros2 run performance_report ...` | D QoS/performance sweep | 실측 실행 차단 |

Demo seed artifact는 위 도구 없이 readiness UI를 시험하기 위한 sample
evidence이며, `readiness_result.json`과 `evidence_index.json`에서 sample
provenance WARN으로 표시된다.

---

*이 문서는 소스 코드 직접 분석을 통해 자동 생성되었습니다.*
