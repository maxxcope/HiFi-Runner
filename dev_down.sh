set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="$ROOT_DIR/.hifirunner-dev"
MAINTAINERS=("mcope4")
CURRENT_USER="$(id -un)"

BACKEND_PID_FILE="$STATE_DIR/backend.pid"
FRONTEND_PID_FILE="$STATE_DIR/frontend.pid"
MODE_FILE="$STATE_DIR/mode"

is_maintainer() {
  local u="$1"
  local m
  for m in "${MAINTAINERS[@]}"; do
    if [[ "$u" == "$m" ]]; then
      return 0
    fi
  done
  return 1
}

is_running() {
  local pid="$1"
  [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null
}

read_pid() {
  local f="$1"
  if [[ -f "$f" ]]; then
    tr -dc '0-9' <"$f"
  fi
}

stop_pid() {
  local pid="$1"
  local label="$2"
  if ! is_running "$pid"; then
    return 0
  fi
  echo "Stopping $label (pid $pid)..."
  kill "$pid" 2>/dev/null || true
  for _ in {1..10}; do
    if ! is_running "$pid"; then
      return 0
    fi
    sleep 0.5
  done
  echo "Force-stopping $label (pid $pid)..."
  kill -9 "$pid" 2>/dev/null || true
}

pid_on_port() {
  local port="$1"
  ss -lntp 2>/dev/null | awk -v p=":$port" '$4 ~ p {print $0}' | sed -n 's/.*pid=\([0-9]\+\).*/\1/p' | head -n1
}

if ! is_maintainer "$CURRENT_USER"; then
  echo "You are not a maintainer, so you cannot stop the shared HiFiRunner instance."
  echo "Ask a maintainer to run ./dev_down.sh."
  exit 1
fi

backend_pid="$(read_pid "$BACKEND_PID_FILE")"
frontend_pid="$(read_pid "$FRONTEND_PID_FILE")"

stop_pid "$backend_pid" "backend"
stop_pid "$frontend_pid" "frontend"

port_8787_pid="$(pid_on_port 8787)"
port_5173_pid="$(pid_on_port 5173)"
stop_pid "$port_8787_pid" "backend on port 8787"
stop_pid "$port_5173_pid" "frontend on port 5173"

rm -f "$BACKEND_PID_FILE" "$FRONTEND_PID_FILE" "$MODE_FILE"

echo "Shared HiFiRunner instance stop attempt completed."
