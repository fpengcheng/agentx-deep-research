#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
FRONTEND_DIR="$ROOT/frontend"
LOG_DIR="${AGENTX_DEV_LOG_DIR:-$ROOT/.agentx-dev-logs}"

BACKEND_HOST="${BACKEND_HOST:-127.0.0.1}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_HOST="${FRONTEND_HOST:-127.0.0.1}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"
API_BASE_URL="${VITE_API_BASE_URL:-http://${BACKEND_HOST}:${BACKEND_PORT}}"
BACKEND_RELOAD="${BACKEND_RELOAD:-1}"

PIDS=()
TAIL_PID=""

require_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing required command: $1" >&2
    exit 1
  fi
}

port_in_use() {
  local port="$1"
  lsof -tiTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1
}

cleanup() {
  echo
  echo "Stopping AgentX dev services..."
  if [[ -n "$TAIL_PID" ]]; then
    kill "$TAIL_PID" >/dev/null 2>&1 || true
  fi
  for pid in "${PIDS[@]}"; do
    kill "$pid" >/dev/null 2>&1 || true
  done
  sleep 1
  for pid in "${PIDS[@]}"; do
    kill -9 "$pid" >/dev/null 2>&1 || true
  done
  echo "Stopped."
}

start_service() {
  local name="$1"
  local log_file="$2"
  shift 2

  echo "Starting $name..."
  : > "$log_file"
  (
    cd "$ROOT"
    "$@"
  ) > "$log_file" 2>&1 &
  PIDS+=("$!")
}

start_frontend() {
  local log_file="$1"

  echo "Starting frontend..."
  : > "$log_file"
  (
    cd "$FRONTEND_DIR"
    VITE_API_BASE_URL="$API_BASE_URL" npm run dev -- --host "$FRONTEND_HOST" --port "$FRONTEND_PORT"
  ) > "$log_file" 2>&1 &
  PIDS+=("$!")
}

require_cmd uv
require_cmd npm
require_cmd lsof

if port_in_use "$BACKEND_PORT"; then
  echo "Port $BACKEND_PORT is already in use. Stop that process or run with BACKEND_PORT=<free-port>." >&2
  exit 1
fi

if port_in_use "$FRONTEND_PORT"; then
  echo "Port $FRONTEND_PORT is already in use. Stop that process or run with FRONTEND_PORT=<free-port>." >&2
  exit 1
fi

if [[ ! -d "$FRONTEND_DIR/node_modules" ]]; then
  echo "frontend/node_modules is missing. Run this once first:" >&2
  echo "  cd $FRONTEND_DIR && npm install" >&2
  exit 1
fi

mkdir -p "$LOG_DIR"
trap cleanup INT TERM EXIT

echo "AgentX Research Workspace dev stack"
echo "Backend:  http://${BACKEND_HOST}:${BACKEND_PORT}"
echo "Frontend: http://${FRONTEND_HOST}:${FRONTEND_PORT}"
echo "API URL:  ${API_BASE_URL}"
echo "Logs:     ${LOG_DIR}"
echo

BACKEND_ARGS=(uv run uvicorn open_deep_research_app.main:app --host "$BACKEND_HOST" --port "$BACKEND_PORT")
if [[ "$BACKEND_RELOAD" == "1" ]]; then
  BACKEND_ARGS+=(--reload)
fi

start_service "backend API" "$LOG_DIR/backend.log" env PYTHONUNBUFFERED=1 "${BACKEND_ARGS[@]}"
start_service "research flow worker" "$LOG_DIR/research-flow-worker.log" env PYTHONUNBUFFERED=1 uv run python -m open_deep_research_app.research_flow.worker
start_service "research run worker" "$LOG_DIR/research-run-worker.log" env PYTHONUNBUFFERED=1 uv run python -m open_deep_research_app.research_runs.worker
start_service "report review worker" "$LOG_DIR/report-review-worker.log" env PYTHONUNBUFFERED=1 uv run python -m open_deep_research_app.report_review.worker
start_frontend "$LOG_DIR/frontend.log"

echo
echo "All services started."
echo "Open: http://${FRONTEND_HOST}:${FRONTEND_PORT}/workspaces"
echo "Health: curl http://${BACKEND_HOST}:${BACKEND_PORT}/api/health"
echo "Press Ctrl+C to stop everything."
echo

tail -n 0 -F "$LOG_DIR"/backend.log \
  "$LOG_DIR"/research-flow-worker.log \
  "$LOG_DIR"/research-run-worker.log \
  "$LOG_DIR"/report-review-worker.log \
  "$LOG_DIR"/frontend.log &
TAIL_PID="$!"

wait "$TAIL_PID"
