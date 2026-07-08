#!/bin/bash
# start-all.sh — start AgentX Research Workspace MVP (backend + workers + frontend)
# Kill existing processes on port 8000 first, then start everything in one tmux session.
# If tmux is not available, background processes are used instead.

set -e

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "=== AgentX Research Workspace MVP ==="

# Kill existing
kill $(lsof -ti :8000) 2>/dev/null || true
pkill -f "research_runs.worker" 2>/dev/null || true
pkill -f "report_review.worker" 2>/dev/null || true
pkill -f "guided_research.worker" 2>/dev/null || true
pkill -f "research_flow.worker" 2>/dev/null || true
sleep 1

if command -v tmux &>/dev/null; then
    SESSION="agentx-mvp"
    tmux kill-session -t "$SESSION" 2>/dev/null || true
    tmux new-session -d -s "$SESSION" -n backend "cd $ROOT && uv run uvicorn open_deep_research_app.main:app --host 0.0.0.0 --port 8000"
    tmux new-window -t "$SESSION" -n research-worker "sleep 3 && cd $ROOT && uv run python -m open_deep_research_app.research_runs.worker"
    tmux new-window -t "$SESSION" -n report-worker "sleep 4 && cd $ROOT && uv run python -m open_deep_research_app.report_review.worker"
    tmux new-window -t "$SESSION" -n gr-worker "sleep 5 && cd $ROOT && uv run python -m open_deep_research_app.guided_research.worker"
    tmux new-window -t "$SESSION" -n rf-worker "sleep 6 && cd $ROOT && uv run python -m open_deep_research_app.research_flow.worker"
    tmux new-window -t "$SESSION" -n frontend "sleep 7 && cd $ROOT/frontend && npm run dev"
    tmux attach -t "$SESSION"
    echo ""
    echo "All six services running in tmux session '$SESSION'."
    echo "Attach: tmux attach -t $SESSION"
    echo "Kill:   tmux kill-session -t $SESSION"
else
    echo "tmux not found — starting in background..."
    nohup uv run uvicorn open_deep_research_app.main:app --host 0.0.0.0 --port 8000 > /tmp/agentx-api.log 2>&1 &
    sleep 2
    nohup uv run python -m open_deep_research_app.research_runs.worker > /tmp/agentx-rw.log 2>&1 &
    sleep 1
    nohup uv run python -m open_deep_research_app.report_review.worker > /tmp/agentx-rvw.log 2>&1 &
    sleep 1
    nohup uv run python -m open_deep_research_app.guided_research.worker > /tmp/agentx-gr.log 2>&1 &
    sleep 1
    nohup uv run python -m open_deep_research_app.research_flow.worker > /tmp/agentx-rf.log 2>&1 &
    sleep 1
    cd "$ROOT/frontend" && npm run dev &
    echo ""
    echo "All six services started."
    echo "Logs: /tmp/agentx-*.log"
    echo "Kill: kill \$(lsof -ti :8000) && pkill -f 'worker'"
fi
