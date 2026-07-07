# MC4ROS2 Demo Benchmark Workspace

This workspace is a small ROS2-style benchmark fixture for the MC4ROS2 web MVP.
It is optimized for Stage A static discovery and Stage E readiness demonstration.

## Why This Shape

- `bench_camera_pkg` publishes a sensor-like topic.
- `bench_perception_pkg` subscribes to camera data and publishes detections.
- `bench_control_pkg` subscribes to detections and publishes an actuator-like command.
- `bench_bringup` provides a launch file with explicit topic parameters and remappings.

The Stage A collector can discover the packages, parse the launch file, scan Python
callbacks, infer a sensor-to-actuator chain, and generate `graph.json`,
`chains.yaml`, and `qos_contract.yaml`.

## Web UI Flow

Use this as the workspace path:

```text
/home/jin/prj_ws/mc4robot/benchmarks/mc4ros2_demo_ws
```

Recommended Stage A settings:

- Runtime query: off, unless a ROS2 graph is already running.
- C++ scan: off.
- LLM suggestions: off for deterministic MVP testing.

Expected Stage A result:

- Packages: 4
- Launch nodes: 3
- Main inferred chain: `/camera/image_raw -> /detections -> /cmd_vel`

## Optional Stage E Seed Artifacts

After creating or opening a session in the web UI, use the Export/Readiness
view's `Load Demo Seed` action. It calls:

```text
POST /api/session/<session_id>/export/demo-seed
```

The seed data is intentionally marked as sample evidence, so the readiness gate
should show warnings that can be acknowledged instead of blocking failures.

For direct filesystem tests, the same fixture can still be copied manually:

```bash
python3 benchmarks/mc4ros2_demo_ws/scripts/seed_mvp_artifacts.py /tmp/mc4ros2-sessions/<session_id>
```
