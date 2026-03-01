#!/usr/bin/env bash
# SocialPilot — Local Quick-Start (no Docker required)
# Usage:
#   chmod +x start.sh && ./start.sh       # start backend + frontend
#   ./start.sh stop                        # stop all services

set -e

GREEN='\033[0;32m'; YELLOW='\033[1;33m'; RED='\033[0;31m'; NC='\033[0m'
info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*"; }

BACKEND_PIDFILE=".socialpilot-backend.pid"
FRONTEND_PIDFILE=".socialpilot-frontend.pid"
PORT="${PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-3000}"

if [[ "$1" == "stop" ]]; then
  for PIDFILE in "$BACKEND_PIDFILE" "$FRONTEND_PIDFILE"; do
    if [[ -f "$PIDFILE" ]]; then
      PID=$(cat "$PIDFILE")
      kill "$PID" 2>/dev/null && info "Stopped process PID $PID" || warn "Process $PID already stopped"
      rm -f "$PIDFILE"
    fi
  done
  info "All SocialPilot services stopped."
  exit 0
fi

if ! command -v python3 &>/dev/null; then
  error "python3 not found. Install Python 3.9+."
  exit 1
fi

if [[ ! -d ".venv" ]]; then
  info "Creating virtual environment..."
  python3 -m venv .venv
fi
source .venv/bin/activate

info "Installing dependencies..."
pip install --quiet --upgrade pip
pip install --quiet fastapi "uvicorn[standard]" pydantic python-dotenv

[[ -f ".env" ]] && export $(grep -v '^#' .env | xargs) && info "Loaded .env"

# ── Start Backend ──────────────────────────────────────────────
info "Starting backend on http://localhost:$PORT ..."
ENVIRONMENT=development python3 backend_main_simple.py &
BACKEND_PID=$!
echo "$BACKEND_PID" > "$BACKEND_PIDFILE"

sleep 2
if kill -0 "$BACKEND_PID" 2>/dev/null; then
  info "Backend running (PID $BACKEND_PID)"
else
  error "Backend failed to start. Check output above."
  rm -f "$BACKEND_PIDFILE"
  exit 1
fi

# FIXED: Serve the frontend via HTTP (not file://) so fetch() requests work.
# Opening index.html as file:// causes API_BASE to resolve to empty string,
# breaking all API calls silently. A local HTTP server fixes this.
info "Starting frontend HTTP server on http://localhost:$FRONTEND_PORT ..."
python3 -m http.server "$FRONTEND_PORT" --bind 127.0.0.1 &>/dev/null &
FRONTEND_PID=$!
echo "$FRONTEND_PID" > "$FRONTEND_PIDFILE"
sleep 1
if kill -0 "$FRONTEND_PID" 2>/dev/null; then
  info "Frontend server running (PID $FRONTEND_PID)"
else
  warn "Could not start frontend HTTP server. Open index.html manually."
fi

echo ""
info "══════════════════════════════════════"
info "  SocialPilot is ready!"
info "  Backend:  http://localhost:$PORT"
info "  API Docs: http://localhost:$PORT/docs"
info "  Frontend: http://localhost:$FRONTEND_PORT"
info "  Stop:     ./start.sh stop"
info "══════════════════════════════════════"

# Open frontend in browser
command -v xdg-open &>/dev/null && xdg-open "http://localhost:$FRONTEND_PORT" 2>/dev/null & true
command -v open &>/dev/null && open "http://localhost:$FRONTEND_PORT" 2>/dev/null & true

wait "$BACKEND_PID"

