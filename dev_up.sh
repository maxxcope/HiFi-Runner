set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="$ROOT_DIR/.hifirunner-dev"
MAINTAINERS=("mcope4")

BACKEND_PID_FILE="$STATE_DIR/backend.pid"
FRONTEND_PID_FILE="$STATE_DIR/frontend.pid"
MODE_FILE="$STATE_DIR/mode"
BACKEND_LOG="$STATE_DIR/backend.log"
FRONTEND_LOG="$STATE_DIR/frontend.log"

BACKEND_URL="http://127.0.0.1:8787"
FRONTEND_URL="http://127.0.0.1:5173"
CURRENT_USER="$(id -un)"

MODE="noreload"
if [[ "${1:-}" == "--reload" ]]; then
  MODE="reload"
elif [[ "${1:-}" == "--noreload" || -z "${1:-}" ]]; then
  MODE="noreload"
else
  echo "Usage: ./dev_up.sh [--reload|--noreload]"
  exit 1
fi

mkdir -p "$STATE_DIR"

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

probe_http() {
  local url="$1"
  curl -fsS "$url" >/dev/null 2>&1
}

print_connection_instructions() {
  echo "To open it in your browser from your own computer:"
  echo
  echo "1. Open a second terminal on your own computer."
  echo
  echo "2. Create an SSH tunnel to this server."
  echo
  echo "   If you connect directly to kh-compute, run:"
  echo "   ssh -N -L 5173:127.0.0.1:5173 -L 8787:127.0.0.1:8787 <your_user>@kh-compute.biology.uwo.ca"
  echo
  echo "   If you connect through a jump host, run:"
  echo "   ssh -J <your_user>@<jump_host> -N -L 5173:127.0.0.1:5173 -L 8787:127.0.0.1:8787 <your_user>@kh-compute.biology.uwo.ca"
  echo
  echo "   Example setup:"
  echo "   ssh -J mcope4@compute.csd.uwo.ca -N -L 5173:127.0.0.1:5173 -L 8787:127.0.0.1:8787 mcope4@kh-compute.biology.uwo.ca"
  echo
  echo "3. Keep that second terminal open."
  echo
  echo "4. In your browser, open:"
  echo "   http://127.0.0.1:5173"
  echo
}

backend_live=0
frontend_live=0
if probe_http "$BACKEND_URL/api/health"; then
  backend_live=1
fi
if probe_http "$FRONTEND_URL"; then
  frontend_live=1
fi
if [[ "$backend_live" -eq 1 && "$frontend_live" -eq 1 ]]; then
  echo "Shared HiFiRunner instance is already running."
  echo "Frontend: $FRONTEND_URL"
  echo "Backend : $BACKEND_URL"
  echo "Shared : single backend + single frontend instance on this host."
  echo
  print_connection_instructions
  echo "Stop everything with: ./dev_down.sh (maintainer only)"
  exit 0
fi

if ! is_maintainer "$CURRENT_USER"; then
  echo "Shared HiFiRunner instance is not fully running right now."
  echo "Backend reachable : $([[ "$backend_live" -eq 1 ]] && echo yes || echo no)"
  echo "Frontend reachable: $([[ "$frontend_live" -eq 1 ]] && echo yes || echo no)"
  echo
  echo "You are not a maintainer, so you cannot start the shared instance."
  echo "Ask a maintainer to run ./dev_up.sh on this server."
  echo
  print_connection_instructions
  exit 0
fi

existing_backend_pid="$(read_pid "$BACKEND_PID_FILE")"
existing_frontend_pid="$(read_pid "$FRONTEND_PID_FILE")"
if is_running "$existing_backend_pid" || is_running "$existing_frontend_pid"; then
  echo "This checkout already has running dev processes."
  echo "Run ./dev_down.sh, then rerun ./dev_up.sh."
  exit 1
fi

backend_script="$ROOT_DIR/scripts/dev_backend_noreload.sh"
if [[ "$MODE" == "reload" ]]; then
  backend_script="$ROOT_DIR/scripts/dev_backend.sh"
fi

echo "Starting backend ($MODE mode)..."
bash "$backend_script" >"$BACKEND_LOG" 2>&1 &
backend_pid=$!
echo "$backend_pid" >"$BACKEND_PID_FILE"

echo "Starting frontend (vite)..."
(
  cd "$ROOT_DIR/frontend"
  npm run dev
) >"$FRONTEND_LOG" 2>&1 &
frontend_pid=$!
echo "$frontend_pid" >"$FRONTEND_PID_FILE"
echo "$MODE" >"$MODE_FILE"

wait_for_http() {
  local url="$1"
  local timeout_s="${2:-45}"
  local start_ts now_ts
  start_ts="$(date +%s)"
  while true; do
    if curl -fsS "$url" >/dev/null 2>&1; then
      return 0
    fi
    now_ts="$(date +%s)"
    if (( now_ts - start_ts >= timeout_s )); then
      return 1
    fi
    sleep 1
  done
}

backend_ready=0
frontend_ready=0
if wait_for_http "$BACKEND_URL/api/health" 60; then
  backend_ready=1
fi
if wait_for_http "$FRONTEND_URL" 60; then
  frontend_ready=1
fi

echo
if [[ "$backend_ready" -eq 1 && "$frontend_ready" -eq 1 ]]; then
  echo "HiFiRunner is up on the server."
else
  echo "HiFiRunner started, but one or more services may still be initializing."
fi
echo "Frontend: $FRONTEND_URL"
echo "Backend : $BACKEND_URL"
echo "Mode    : $MODE"
echo "Logs    :"
echo "  $BACKEND_LOG"
echo "  $FRONTEND_LOG"
echo "Shared : single backend + single frontend instance on this host."
echo
print_connection_instructions
echo "Stop everything with: ./dev_down.sh (maintainer only)"
