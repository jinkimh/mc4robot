# New MC4ROS2 Requirements

## 1. Purpose

MC4ROS2 is a local verification-preparation workbench for ROS2 systems.

The system reads a local ROS2 workspace, discovers the runtime-relevant graph,
helps the user fix RT-critical chains and QoS contracts, collects timing and
communication evidence, and exports a Stage E input package for formal
verification tools such as UPPAAL or TChecker.

The previous implementation under `mc4ros2/` is reference material only. The new
system will reuse useful tools, formats, and lessons where appropriate, but the
product structure, user flow, data model, and orchestration should be designed
again from first principles.

## 2. Product Direction

The recommended product form is a local web workbench:

```text
Ubuntu ROS2 machine
  local backend
    - ROS2 CLI integration
    - ros2_tracing execution
    - tracetools_analysis reduction
    - performance_test calibration
    - artifact/session storage

  browser UI
    - project import
    - graph and chain review
    - trace execution control
    - logs and progress
    - artifact viewer/editor
    - Stage E export
```

This is not a cloud service. ROS2 execution, tracing, and file access happen on
the local Ubuntu machine. The browser is only the user interface.

## 3. Scope

### Included

- Import a local ROS2 workspace or package directory.
- Discover packages, launch files, nodes, topics, services, callbacks, callback
  groups, executors, and QoS settings.
- Generate and review RT-critical chain candidates.
- Fix analysis contracts: selected chains, deadlines, QoS, RMW, scenario set.
- Collect trace evidence through `ros2_tracing`.
- Reduce traces into timing bounds through `tracetools_analysis`.
- Calibrate communication and burst behavior through `performance_test` or a
  compatible measurement backend.
- Store all work in resumable sessions.
- Export a Stage E input bundle.

### Excluded From The First Product

- Reusing the old UI as-is.
- Cloud deployment.
- Remote ROS2 machine management.
- Developing a new model checker.
- Full automatic mocking of hardware-dependent systems.
- Direct modification of the user's ROS2 workspace.
- Full Stage F counterexample reproduction and automatic repair.

Stage E model generation and Stage F reproduction may be added later, but the
first product must make Stage E inputs trustworthy before expanding scope.

## 4. Core Artifacts

The new system must preserve a clear artifact contract.

| Artifact | Purpose |
| --- | --- |
| `graph.json` | Nodes, topics, services, callbacks, QoS, and connectivity |
| `chains.yaml` | User-approved RT-critical chains and deadlines |
| `qos_contract.yaml` | Fixed QoS/RMW assumptions used by analysis |
| `scenario_meta.json` | Trace scenario environment and execution metadata |
| `tasks.yaml` | Callback/task timing model for formal verification |
| `e2e.csv` | Chain-level end-to-end latency statistics |
| `bounds_report.md` | Timing-bound confidence, risks, and recommendations |
| `arrival_model.yaml` | Topic arrival, burst, latency, throughput, and drop model |
| `rmw_sensitivity.md` | RMW/QoS sensitivity report |
| `pipeline_summary.md` | Human-readable summary of the full session |
| `stage_e_input.zip` | Export bundle for downstream formal-verification tooling |

## 5. Functional Requirements

### FR-001: Project Import

The system must register a user-selected local ROS2 workspace or package
directory as an analysis project.

It must detect:

- `package.xml`
- `CMakeLists.txt`
- `setup.py`
- launch files
- source vs install workspace layout
- ROS distro
- active RMW implementation
- relevant environment variables

### FR-002: Static Discovery

The system must statically inspect launch files and source files to extract:

- nodes
- publishers
- subscribers
- services and clients
- timers
- callback symbols where possible
- callback group declarations
- executor declarations
- message types
- QoS declarations

Static discovery results must include provenance. The user should be able to see
which file or line produced a node, topic, or QoS assumption when available.

### FR-003: Runtime Discovery

When a ROS2 system is running, the system must optionally query live runtime
state through ROS2 CLI commands.

Minimum runtime queries:

- `ros2 node list`
- `ros2 node info`
- `ros2 topic list -t`
- `ros2 topic info -v`
- `ros2 topic hz` with timeout

Runtime data must be merged with static data. Conflicts must be shown explicitly
instead of silently overwritten.

### FR-004: Graph Generation

The system must generate `graph.json` from static and runtime discovery.

The graph must include:

- node identity
- package and executable where known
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

### FR-005: Chain Candidate Generation

The system must suggest RT-critical chain candidates from the graph.

Candidate detection should prioritize:

- sensor-to-actuator paths
- control-loop paths
- high-rate topics
- topics with deadline QoS
- paths ending in command topics such as `/cmd_vel`
- user-provided chain hints

Each candidate must include a rationale. Automatic suggestions are drafts, not
contracts.

### FR-006: Chain Approval

The user must be able to approve, edit, create, or delete chains.

Approved chains must include:

- chain ID
- human-readable name
- ordered nodes and topics
- deadline
- trigger model
- priority
- rationale

Only approved chains are used by later analysis stages.

### FR-007: QoS Contract

The system must generate `qos_contract.yaml` for all topics used by approved
chains.

The contract must include:

- reliability
- durability
- history policy
- depth
- deadline
- lifespan where available
- RMW implementation
- source of each value
- user override markers

User overrides must be preserved with edit history.

### FR-008: Trace Scenario Planning

The system must define trace scenarios for approved chains.

Minimum scenario types:

- `normal`
- `max_load`
- `burst`

Each scenario must specify:

- duration
- warmup
- tracepoint preset
- load generator settings
- dummy publisher or bag playback inputs if used
- RMW
- CPU/core assumptions
- expected chain coverage

### FR-009: Trace Execution

The system must run trace collection through `ros2_tracing`.

It must:

- start and stop sessions reliably
- stream execution logs to the UI
- enforce timeouts
- store traces by scenario
- write `scenario_meta.json`
- allow cancellation
- preserve command logs

Partial failure must be supported. If one scenario fails, successful scenarios
remain usable.

### FR-010: Timing Reduction

The system must reduce trace data into timing models.

It must compute:

- callback duration p50, p99, p99.9
- WCET estimate
- jitter estimate
- blocking estimate when observable
- E2E latency by chain
- deadline margin
- sample count
- scenario source
- confidence level

Outputs:

- `tasks.yaml`
- `e2e.csv`
- `bounds_report.md`

### FR-011: Bound Policy Management

The system must make timing-bound policy explicit and editable.

Policy fields:

- percentile: p99, p99.9, p99.99
- margin percentage
- outlier policy
- minimum sample count
- scenario selection policy
- heavy-tail handling

Changing the policy must regenerate affected timing artifacts while preserving
the previous run history.

### FR-012: Communication Calibration

The system must produce an arrival and burst model for chain topics.

It should use `performance_test` where available and allow compatible backends
later.

The generated `arrival_model.yaml` must include:

- nominal rate
- minimum inter-arrival time
- maximum inter-arrival time where available
- burst window
- maximum messages per window
- drop condition
- latency p50, p99, p99.9, worst observed
- throughput
- RMW
- QoS used during measurement
- confidence level

### FR-013: RMW Sensitivity

The system must compare supported RMW implementations when configured.

Minimum supported RMW targets:

- `rmw_cyclonedds_cpp`
- `rmw_fastrtps_cpp`

The output `rmw_sensitivity.md` must explain how RMW choice affects latency,
throughput, drop behavior, and recommended conservatism for Stage E.

### FR-014: Artifact Viewer And Editor

The UI must allow users to inspect generated artifacts.

Supported artifact types:

- YAML
- JSON
- CSV
- Markdown
- logs

YAML and JSON artifacts must support controlled editing. Edited fields must be
marked as user overrides when they affect analysis contracts.

### FR-015: Stage E Readiness Check

Before export, the system must validate whether the session is ready for Stage E.

Required checks:

- every chain has a deadline
- every chain callback appears in `tasks.yaml`
- every chain topic appears in `qos_contract.yaml`
- every chain topic appears in `arrival_model.yaml`
- every WCET value is greater than zero
- RMW assumptions are consistent across artifacts
- low sample-count tasks are warned
- low-confidence estimates are warned
- manual overrides are listed

Export must block on FAIL items. WARN items may proceed only with explicit user
acknowledgement.

### FR-016: Export

The system must generate `stage_e_input.zip`.

The export bundle must include:

- `graph.json`
- `chains.yaml`
- `qos_contract.yaml`
- `scenario_meta.json` files
- `tasks.yaml`
- `e2e.csv`
- `bounds_report.md`
- `arrival_model.yaml`
- `rmw_sensitivity.md`
- `pipeline_summary.md`
- readiness-check result
- command logs or references to command logs

## 6. Session Requirements

Every analysis must run inside a session.

Each session must store:

- session ID
- project path
- creation time
- ROS environment
- stage status
- artifacts
- command history
- logs
- user approvals
- user overrides
- export history

Sessions must be resumable after backend restart.

## 7. Non-Functional Requirements

### NFR-001: Local-First Operation

The system must run on the same Ubuntu machine that can execute the target ROS2
workspace. No cloud dependency is required for core operation.

### NFR-002: Safety

The system must not directly modify the source ROS2 workspace.

Any proposed change to launch files, parameters, mocking setup, or
instrumentation must be presented as a patch or generated sidecar file.

### NFR-003: Reproducibility

Every generated timing or arrival value must be traceable to:

- input project
- scenario
- command
- tool version where available
- RMW
- QoS
- CPU/system metadata
- policy used to compute the value

### NFR-004: Uncertainty Disclosure

The system must not present estimates as proof.

The UI and artifacts must clearly mark:

- low sample count
- missing runtime data
- trace coverage gaps
- mocked inputs
- heavy-tail distributions
- estimated blocking
- inconsistent static/runtime discovery

### NFR-005: Extensibility

The architecture must allow replacement or addition of:

- tracing backends
- trace reducers
- communication measurement backends
- bound policies
- Stage E model-generation backends

### NFR-006: Compatibility

Initial target environment:

- Ubuntu 22.04 or 24.04
- ROS2 Humble or newer
- Chromium/Chrome, Firefox, or Edge
- LTTng-supported host
- Python backend
- local browser UI

### NFR-007: Performance

The system should target:

- static graph generation for medium ROS2 workspaces within 30 seconds
- trace reduction for 100k events within 60 seconds
- UI interactions under 2 seconds for normal artifact views
- log streaming latency under 500 ms

## 8. Development Principles

1. Build the new product around the artifact contract, not around the previous UI.
2. Treat automation as draft generation. The user approves contracts.
3. Preserve provenance for every inferred fact.
4. Prefer small, inspectable artifacts over hidden state.
5. Make uncertainty visible.
6. Keep original ROS2 workspaces read-only by default.
7. Optimize the MVP for producing a trustworthy Stage E input bundle.

## 9. MVP

The first milestone should focus on the shortest useful path to a Stage E-ready
bundle.

MVP requirements:

1. Import local ROS2 workspace.
2. Generate a static `graph.json`.
3. Let the user define or approve at least one chain.
4. Generate `chains.yaml`.
5. Generate `qos_contract.yaml`.
6. Accept existing trace data or sample trace data.
7. Generate `tasks.yaml`.
8. Generate `e2e.csv`.
9. Generate `bounds_report.md`.
10. Run Stage E readiness checks.
11. Export `stage_e_input.zip`.

The MVP may defer live trace execution, full communication calibration, and RMW
sensitivity comparison if the artifact interfaces are already designed to accept
those results later.

## 10. Reference Material

The following moved documents are historical references:

- `mc4ros2/docs/MC4ROS2_GUI_r1.MD`
- `mc4ros2/docs/MC4ROS2_Pipeline_Design.md`
- `mc4ros2/docs/MC4ROS2_Pipeline_Requirements.md`
- `mc4ros2/docs/TOOLS_DESCRIPTION.md`

They should inform the new system, but they are not binding implementation
requirements.
