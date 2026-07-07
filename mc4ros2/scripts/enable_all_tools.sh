#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BACKEND_DIR="$ROOT_DIR/mc4ros2-web/backend"
TOOLS_DIR="$ROOT_DIR/tools"
VENV_DIR="$BACKEND_DIR/.venv"

BUILD_PERF_TEST=0
BUILD_TRACING_OVERLAY=0
STRICT_SYSTEM_CHECK=0
INSTALL_SYSTEM=0
PYTHON_BIN="${PYTHON_BIN:-python3}"
ROS_DISTRO="${ROS_DISTRO:-humble}"
PERF_PLUGIN="${PERF_PLUGIN:-ROS2}"
TRACE_OVERLAY_DIR="${TRACE_OVERLAY_DIR:-$ROOT_DIR/.tracing_overlay/ros2_tracing_humble}"

log() { printf '[INFO] %s\n' "$*"; }
warn() { printf '[WARN] %s\n' "$*" >&2; }
die() { printf '[ERROR] %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<EOF
Usage: $(basename "$0") [options]

Activate/install MC4ROS2 toolchain dependencies for Stage B/C/D.

Options:
  --install-system      Install required system packages via apt (sudo/root required)
  --with-system         Alias of --install-system (backward compatible)
  --build-perf-test     Build local performance_test binary with colcon
  --build-tracing-overlay Build ROS tracing overlay (tracetools) for runtime instrumentation
  --strict-system-check Fail if system binaries (lttng/babeltrace2/ros2) are missing
  --ros-distro <name>   ROS distro for setup/build environment (default: $ROS_DISTRO)
  --python <path>       Python executable for venv creation (default: $PYTHON_BIN)
  --perf-plugin <name>  PERFORMANCE_TEST_PLUGIN for colcon build (default: $PERF_PLUGIN)
  -h, --help            Show this help

Examples:
  $(basename "$0")
  $(basename "$0") --install-system
  $(basename "$0") --build-perf-test
  $(basename "$0") --install-system --build-tracing-overlay
EOF
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "Command not found: $1"
}

configure_venv_system_python_paths() {
  local pyver site_dir pth_file
  pyver="$(python -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
  site_dir="$VENV_DIR/lib/python${pyver}/site-packages"
  pth_file="$site_dir/_mc4ros2_system_dist_packages.pth"
  mkdir -p "$site_dir"

  local -a candidates=(
    "/usr/lib/python3/dist-packages"
    "/usr/lib/python${pyver}/dist-packages"
    "/usr/local/lib/python${pyver}/dist-packages"
  )

  {
    for p in "${candidates[@]}"; do
      [[ -d "$p" ]] && echo "$p"
    done
  } > "$pth_file"

  log "Configured venv system dist-packages bridge: $pth_file"
}

parse_args() {
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --install-system)
        INSTALL_SYSTEM=1
        shift
        ;;
      --with-system)
        INSTALL_SYSTEM=1
        warn "--with-system is deprecated; use --install-system."
        shift
        ;;
      --build-perf-test)
        BUILD_PERF_TEST=1
        shift
        ;;
      --build-tracing-overlay)
        BUILD_TRACING_OVERLAY=1
        shift
        ;;
      --strict-system-check)
        STRICT_SYSTEM_CHECK=1
        shift
        ;;
      --ros-distro)
        [[ $# -ge 2 ]] || die "--ros-distro requires a value"
        ROS_DISTRO="$2"
        shift 2
        ;;
      --python)
        [[ $# -ge 2 ]] || die "--python requires a value"
        PYTHON_BIN="$2"
        shift 2
        ;;
      --perf-plugin)
        [[ $# -ge 2 ]] || die "--perf-plugin requires a value"
        PERF_PLUGIN="$2"
        shift 2
        ;;
      -h|--help)
        usage
        exit 0
        ;;
      *)
        die "Unknown argument: $1"
        ;;
    esac
  done
}

install_system_packages() {
  require_cmd apt-get

  local -a apt_packages=(
    lttng-tools
    babeltrace2
    python3-bt2
    python3-babeltrace
    python3-lttng
    liblttng-ctl-dev
    liblttng-ust-dev
    "ros-${ROS_DISTRO}-ros2trace"
    "ros-${ROS_DISTRO}-tracetools-launch"
  )

  local -a runner=()
  if [[ "$EUID" -ne 0 ]]; then
    command -v sudo >/dev/null 2>&1 || die "sudo not found. Re-run as root or install sudo."
    runner=(sudo)
  fi

  log "Installing system packages via apt: ${apt_packages[*]}"
  "${runner[@]}" apt-get update -y
  "${runner[@]}" apt-get install -y "${apt_packages[@]}"
}

setup_backend_venv_and_python_tools() {
  require_cmd "$PYTHON_BIN"
  [[ -d "$BACKEND_DIR" ]] || die "Backend directory not found: $BACKEND_DIR"
  [[ -f "$BACKEND_DIR/requirements.txt" ]] || die "requirements.txt not found: $BACKEND_DIR/requirements.txt"

  if [[ ! -d "$VENV_DIR" ]]; then
    log "Creating backend venv: $VENV_DIR"
    "$PYTHON_BIN" -m venv "$VENV_DIR"
  fi

  # shellcheck disable=SC1091
  source "$VENV_DIR/bin/activate"
  export PIP_REQUIRE_VIRTUALENV=true
  configure_venv_system_python_paths

  log "Installing Python packages in venv: $VENV_DIR"
  [[ "$(python -c 'import sys; print(sys.prefix)')" == "$VENV_DIR" ]] || die "Failed to activate venv: $VENV_DIR"
  python -m pip install --upgrade pip setuptools wheel
  python -m pip install -r "$BACKEND_DIR/requirements.txt"

  local -a editable_packages=(
    "$TOOLS_DIR/ros2_tracing/tracetools_trace"
    "$TOOLS_DIR/ros2_tracing/tracetools_read"
    "$TOOLS_DIR/tracetools_analysis/tracetools_analysis"
    "$TOOLS_DIR/performance_test/performance_report"
    "$TOOLS_DIR/performance_test/plotter"
  )

  for pkg in "${editable_packages[@]}"; do
    [[ -e "$pkg" ]] || die "Package path not found: $pkg"
    log "Installing editable package: $pkg"
    python -m pip install -e "$pkg"
  done
}

build_local_perf_test() {
  require_cmd colcon
  [[ -d "$TOOLS_DIR/performance_test" ]] || die "performance_test directory not found"

  if [[ -f "/opt/ros/${ROS_DISTRO}/setup.bash" ]]; then
    # shellcheck disable=SC1091
    # Some ROS setup scripts reference unset vars and can fail under `set -u`.
    set +u
    source "/opt/ros/${ROS_DISTRO}/setup.bash"
    set -u
  else
    warn "ROS setup not found: /opt/ros/${ROS_DISTRO}/setup.bash"
    warn "Continuing anyway. Build may fail without ROS environment."
  fi

  log "Building local performance_test (plugin: $PERF_PLUGIN)"
  (
    cd "$TOOLS_DIR/performance_test"
    colcon build \
      --merge-install \
      --packages-select performance_test performance_report \
      --cmake-args \
        -DCMAKE_BUILD_TYPE=Release \
        "-DPERFORMANCE_TEST_PLUGIN=${PERF_PLUGIN}"
  )
}

build_tracing_overlay() {
  require_cmd git
  require_cmd colcon
  require_cmd pkg-config

  if ! pkg-config --exists lttng-ust; then
    die "lttng-ust development files not found. Install with --install-system (requires sudo)."
  fi

  mkdir -p "$(dirname "$TRACE_OVERLAY_DIR")"
  if [[ ! -d "$TRACE_OVERLAY_DIR/.git" ]]; then
    log "Cloning ros2_tracing (humble): $TRACE_OVERLAY_DIR"
    git clone --depth 1 --branch humble https://github.com/ros2/ros2_tracing.git "$TRACE_OVERLAY_DIR"
  else
    log "Refreshing ros2_tracing repo: $TRACE_OVERLAY_DIR"
    (
      cd "$TRACE_OVERLAY_DIR"
      git fetch --depth 1 origin humble
      git checkout humble
      git reset --hard origin/humble
    )
  fi

  if [[ -f "/opt/ros/${ROS_DISTRO}/setup.bash" ]]; then
    # shellcheck disable=SC1091
    set +u
    source "/opt/ros/${ROS_DISTRO}/setup.bash"
    set -u
  else
    die "ROS setup not found: /opt/ros/${ROS_DISTRO}/setup.bash"
  fi

  log "Building tracing overlay (tracetools) at: $TRACE_OVERLAY_DIR"
  (
    cd "$TRACE_OVERLAY_DIR"
    colcon build \
      --merge-install \
      --packages-select tracetools \
      --allow-overriding tracetools \
      --cmake-clean-cache \
      --cmake-args \
        -DTRACETOOLS_DISABLED=OFF \
        -DTRACETOOLS_TRACEPOINTS_EXCLUDED=OFF
  )

  # shellcheck disable=SC1091
  set +u
  source "/opt/ros/${ROS_DISTRO}/setup.bash"
  source "$TRACE_OVERLAY_DIR/install/setup.bash"
  set -u

  if ros2 run tracetools status >/tmp/mc4ros2_tracetools_status.log 2>&1; then
    log "Tracing overlay status: enabled"
  else
    warn "Tracing overlay built, but status is still disabled:"
    warn "$(head -n 3 /tmp/mc4ros2_tracetools_status.log)"
    warn "Start backend from a shell sourcing: /opt/ros/${ROS_DISTRO}/setup.bash then $TRACE_OVERLAY_DIR/install/setup.bash"
  fi
}

verify_installation() {
  # shellcheck disable=SC1091
  source "$VENV_DIR/bin/activate"
  export PIP_REQUIRE_VIRTUALENV=true
  log "Verifying Python tool imports"
  STRICT_SYSTEM_CHECK="$STRICT_SYSTEM_CHECK" python - <<'PY'
import os

strict = os.environ.get("STRICT_SYSTEM_CHECK", "0") == "1"
checks = [
    ("tracetools_analysis.loading", True),
    ("tracetools_trace.trace", False),
    ("tracetools_read", False),
    ("performance_report", False),
]
ok = True
for mod, needs_babeltrace in checks:
    try:
        __import__(mod)
        print(f"[OK] {mod}")
    except ModuleNotFoundError as e:
        # tracetools_analysis uses system-provided Babeltrace Python bindings.
        if needs_babeltrace and e.name in {"babeltrace", "bt2"}:
            print(
                f"[WARN] {mod}: missing system Babeltrace Python bindings "
                f"({e.name}); cannot be installed via venv"
            )
            if strict:
                ok = False
                print(
                    f"[FAIL] {mod}: strict mode requires system Babeltrace Python bindings"
                )
        else:
            ok = False
            print(f"[FAIL] {mod}: {type(e).__name__}: {e}")
    except Exception as e:
        ok = False
        print(f"[FAIL] {mod}: {type(e).__name__}: {e}")
if not ok:
    raise SystemExit(1)
PY

  local missing=0
  for bin in lttng babeltrace2 ros2; do
    if command -v "$bin" >/dev/null 2>&1; then
      log "$bin found: $(command -v "$bin")"
    else
      warn "$bin not found in PATH (system tool, cannot be installed via venv)"
      missing=1
    fi
  done
  if [[ "$STRICT_SYSTEM_CHECK" -eq 1 && "$missing" -eq 1 ]]; then
    die "Missing required system binaries. Install them with OS package manager and re-run."
  fi

  local perf_wrapper="$ROOT_DIR/scripts/run_perf_test_real.sh"
  [[ -x "$perf_wrapper" ]] || die "perf_test wrapper not found or not executable: $perf_wrapper"

  local -a perf_bins=(
    "$TOOLS_DIR/performance_test/install/performance_test/lib/performance_test/perf_test"
    "$TOOLS_DIR/performance_test/install/lib/performance_test/perf_test"
  )
  local perf_found=0
  for perf_bin in "${perf_bins[@]}"; do
    if [[ -x "$perf_bin" ]]; then
      log "local perf_test found: $perf_bin"
      perf_found=1
      break
    fi
  done
  if [[ "$perf_found" -eq 0 ]]; then
    if [[ "$STRICT_SYSTEM_CHECK" -eq 1 ]]; then
      die "local perf_test binary not found. Run with --build-perf-test."
    fi
    warn "local perf_test binary not found in expected install paths"
    warn "Run with --build-perf-test if you need Stage D real execution mode."
  fi

  if [[ "$STRICT_SYSTEM_CHECK" -eq 1 ]]; then
    "$perf_wrapper" --help >/dev/null
    log "perf_test wrapper probe OK: $perf_wrapper"
  fi
}

main() {
  parse_args "$@"

  [[ -d "$ROOT_DIR" ]] || die "Project root not found: $ROOT_DIR"
  [[ -d "$TOOLS_DIR" ]] || die "tools directory not found: $TOOLS_DIR"

  log "Project root: $ROOT_DIR"
  log "ROS_DISTRO: $ROS_DISTRO"
  log "Python: $PYTHON_BIN"

  if [[ "$INSTALL_SYSTEM" -eq 1 ]]; then
    install_system_packages
  fi

  setup_backend_venv_and_python_tools

  if [[ "$BUILD_PERF_TEST" -eq 1 ]]; then
    build_local_perf_test
  fi

  if [[ "$BUILD_TRACING_OVERLAY" -eq 1 ]]; then
    build_tracing_overlay
  fi

  verify_installation

  cat <<EOF

[DONE] Tool activation completed.

Next step examples:
  1) Run backend:
     cd "$BACKEND_DIR" && source .venv/bin/activate && uvicorn app.main:app --port 8000
  2) If local perf_test was built:
     source "$TOOLS_DIR/performance_test/install/setup.bash"
  3) If tracing overlay was built:
     source "/opt/ros/${ROS_DISTRO}/setup.bash" && source "$TRACE_OVERLAY_DIR/install/setup.bash"
EOF
}

main "$@"
