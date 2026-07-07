#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ROS_DISTRO="${ROS_DISTRO:-humble}"
ROS_SETUP_DEFAULT="/opt/ros/${ROS_DISTRO}/setup.bash"
TRACE_OVERLAY_DEFAULT="${ROOT_DIR}/.tracing_overlay/ros2_tracing_humble/install/setup.bash"

ROS_SETUP="${ROS_SETUP_DEFAULT}"
TRACE_OVERLAY_SETUP="${TRACE_OVERLAY_SETUP:-${TRACE_OVERLAY_DEFAULT}}"
DOMAIN_ID="${ROS_DOMAIN_ID:-}"
CHECK_LTTNG=1
DECLARE_SOURCES=()

log() { printf '[INFO] %s\n' "$*"; }
warn() { printf '[WARN] %s\n' "$*" >&2; }
die() { printf '[ERROR] %s\n' "$*" >&2; exit 1; }

usage() {
  cat <<EOF
Usage:
  $(basename "$0") [options] -- <target command...>

Purpose:
  Run a target command in tracing-enabled ROS environment automatically:
  1) source ROS setup
  2) source extra setup(s) (optional, in given order)
  3) source tracing overlay
  4) verify 'ros2 run tracetools status' == Tracing enabled
  5) run target command

Options:
  --ros-setup <path>        ROS setup.bash path
                            (default: ${ROS_SETUP_DEFAULT})
  --overlay-setup <path>    tracing overlay setup.bash path
                            (default: ${TRACE_OVERLAY_DEFAULT})
  --source <path>           extra setup.bash to source (repeatable)
                            ex) --source ~/ros2_prj/sim_ws/install/setup.bash
  --domain-id <id>          set ROS_DOMAIN_ID before running command
  --skip-lttng-check        skip 'lttng list -u' check
  -h, --help                show help

Examples:
  $(basename "$0") --domain-id 96 -- \\
    ros2 launch rl_f1tenth rl_f1tenth_local_gym_bridge.launch.py

  $(basename "$0") \\
    --source ~/ros2_prj/sim_ws/install/setup.bash \\
    --source ~/ros2_prj/rl_f1tenth/install/setup.bash \\
    --domain-id 96 -- \\
    /home/jin/ros2_prj/rl_f1tenth/run_best_sim.sh --max-speed 6.8
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --ros-setup)
      [[ $# -ge 2 ]] || die "--ros-setup requires a value"
      ROS_SETUP="$2"
      shift 2
      ;;
    --overlay-setup)
      [[ $# -ge 2 ]] || die "--overlay-setup requires a value"
      TRACE_OVERLAY_SETUP="$2"
      shift 2
      ;;
    --source)
      [[ $# -ge 2 ]] || die "--source requires a value"
      DECLARE_SOURCES+=("$2")
      shift 2
      ;;
    --domain-id)
      [[ $# -ge 2 ]] || die "--domain-id requires a value"
      DOMAIN_ID="$2"
      shift 2
      ;;
    --skip-lttng-check)
      CHECK_LTTNG=0
      shift
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    --)
      shift
      break
      ;;
    *)
      die "Unknown argument: $1 (use -- before target command)"
      ;;
  esac
done

[[ $# -gt 0 ]] || die "Target command is required. Use: $(basename "$0") [options] -- <command...>"
[[ -f "$ROS_SETUP" ]] || die "ROS setup script not found: $ROS_SETUP"
[[ -f "$TRACE_OVERLAY_SETUP" ]] || die "Tracing overlay setup not found: $TRACE_OVERLAY_SETUP"

set +u
# shellcheck disable=SC1090
source "$ROS_SETUP"
for setup_file in "${DECLARE_SOURCES[@]}"; do
  [[ -f "$setup_file" ]] || die "extra setup script not found: $setup_file"
  # shellcheck disable=SC1090
  source "$setup_file"
done
# shellcheck disable=SC1090
source "$TRACE_OVERLAY_SETUP"
set -u

if [[ -n "$DOMAIN_ID" ]]; then
  export ROS_DOMAIN_ID="$DOMAIN_ID"
fi

if ! command -v ros2 >/dev/null 2>&1; then
  die "ros2 command not found after sourcing setup scripts."
fi

status_text="$(ros2 run tracetools status 2>&1 || true)"
if ! grep -qi "Tracing enabled" <<<"$status_text"; then
  printf '%s\n' "$status_text" >&2
  die "Tracing is not enabled. Check overlay build/path."
fi

if [[ "$CHECK_LTTNG" -eq 1 ]]; then
  if command -v lttng >/dev/null 2>&1; then
    lttng_out="$(lttng list -u 2>&1 || true)"
    if grep -qi "session daemon" <<<"$lttng_out"; then
      warn "lttng session daemon unavailable; trying to start user-level daemon..."
      lttng-sessiond --background >/dev/null 2>&1 || true
      sleep 1
      lttng_out="$(lttng list -u 2>&1 || true)"
    fi
    if ! grep -q "ros2:" <<<"$lttng_out"; then
      warn "No live 'ros2:' UST events yet. This is normal before target nodes start."
    fi
  else
    warn "lttng command not found; skip UST event check."
  fi
fi

log "Tracing enabled"
log "ROS_DISTRO=${ROS_DISTRO:-unknown}"
log "ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-unset}"
log "Executing: $*"

exec "$@"
