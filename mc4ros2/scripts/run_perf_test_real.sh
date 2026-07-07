#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROS_DISTRO="${ROS_DISTRO:-humble}"
ROS_SETUP="/opt/ros/${ROS_DISTRO}/setup.bash"
PERF_SETUP="${ROOT_DIR}/tools/performance_test/install/setup.bash"
PERF_BIN="${ROOT_DIR}/tools/performance_test/install/lib/performance_test/perf_test"

[[ -f "$ROS_SETUP" ]] || {
  echo "[ERROR] ROS setup script not found: $ROS_SETUP" >&2
  exit 1
}
[[ -f "$PERF_SETUP" ]] || {
  echo "[ERROR] performance_test setup script not found: $PERF_SETUP" >&2
  echo "[ERROR] Build first: ./scripts/enable_all_tools.sh --build-perf-test" >&2
  exit 1
}
[[ -x "$PERF_BIN" ]] || {
  echo "[ERROR] performance_test binary not found: $PERF_BIN" >&2
  echo "[ERROR] Build first: ./scripts/enable_all_tools.sh --build-perf-test" >&2
  exit 1
}

# ROS setup scripts can reference unset vars; avoid failing under `set -u`.
set +u
# shellcheck disable=SC1090
source "$ROS_SETUP"
# shellcheck disable=SC1090
source "$PERF_SETUP"
set -u

exec "$PERF_BIN" "$@"
