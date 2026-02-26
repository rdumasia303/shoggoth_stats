#!/usr/bin/env bash
# CRUCIBLE — setup script
#
# This script will:
#   1. Build a Python virtual environment
#   2. Install dependencies (FastAPI, uvicorn, psutil, pynvml)
#   3. Configure nginx as a reverse proxy
#   4. Install and start a systemd service
#   5. Verify the whole thing didn't catch fire
#
# It requires sudo for nginx and systemd operations.
# Everything else is unprivileged. As it should be.
#
# Run:
#   bash setup.sh
#
# Then:
#   http://localhost          — browser dashboard (the UI with feelings)
#   python3 tui.py            — terminal dashboard (the UI with the same feelings, in a terminal)

set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"

# ── colours, because even shell scripts deserve a little dignity ─────────────
TEAL='\033[38;2;0;212;170m'
DIM='\033[2m'
RED='\033[38;2;255;68;85m'
AMBER='\033[38;2;255;149;0m'
BOLD='\033[1m'
RESET='\033[0m'

say()  { printf "  ${TEAL}▪${RESET} %s\n" "$*"; }
dim()  { printf "  ${DIM}%s${RESET}\n" "$*"; }
ok()   { printf "  ${TEAL}✓${RESET} %s\n" "$*"; }
warn() { printf "  ${AMBER}!${RESET} %s\n" "$*"; }
fail() { printf "  ${RED}✗${RESET} %s\n" "$*"; }
step() { printf "\n${BOLD}${TEAL}[%s]${RESET} %s\n" "$1" "$2"; }

printf "\n"
printf "${BOLD}${TEAL}  CRUCIBLE${RESET}${DIM} — the machine wakes up${RESET}\n"
printf "${DIM}  ------------------------------------------------------${RESET}\n"
printf "${DIM}  installing system monitoring with a dark sense of humour${RESET}\n"
printf "\n"

# ── 1. Python virtual environment ─────────────────────────────────────────────
step "1/4" "Python virtual environment"
say "creating venv at $DIR/venv ..."
python3 -m venv "$DIR/venv"

say "upgrading pip (pip has opinions about being out of date) ..."
"$DIR/venv/bin/pip" install --upgrade pip -q

say "installing dependencies: FastAPI, uvicorn, psutil, pynvml ..."
"$DIR/venv/bin/pip" install -r "$DIR/requirements.txt" -q

ok "python environment ready"
dim "  fastapi + uvicorn: the backend that serves the data"
dim "  psutil:            knows things about your machine you probably forgot"
dim "  pynvml:            the GPU whisperer (fails gracefully if no NVIDIA card)"

# ── 2. nginx ──────────────────────────────────────────────────────────────────
step "2/4" "nginx reverse proxy"
say "removing default nginx site (it was never helping anyone) ..."
sudo rm -f /etc/nginx/sites-enabled/default

say "installing CRUCIBLE nginx config ..."
sudo cp "$DIR/nginx-dashboard.conf" /etc/nginx/sites-available/system-dashboard
sudo ln -sf \
    /etc/nginx/sites-available/system-dashboard \
    /etc/nginx/sites-enabled/system-dashboard

say "testing nginx config (please be valid) ..."
if sudo nginx -t 2>/dev/null; then
    ok "nginx config is valid"
else
    fail "nginx config failed validation"
    warn "you may need to fix $DIR/nginx-dashboard.conf"
    warn "or check if another service is on port 80"
    exit 1
fi

say "reloading nginx ..."
sudo systemctl reload nginx
ok "nginx configured"
dim "  requests to :80 will now route to uvicorn at :8100"
dim "  no, you don't need to remember that"

# ── 3. systemd service ────────────────────────────────────────────────────────
step "3/4" "systemd service"
say "installing system-dashboard.service ..."
sudo cp "$DIR/system-dashboard.service" /etc/systemd/system/
sudo systemctl daemon-reload

say "enabling service (will survive reboots) ..."
sudo systemctl enable system-dashboard

say "starting service ..."
sudo systemctl restart system-dashboard
ok "service installed and started"
dim "  the machine now monitors itself automatically"
dim "  even when you're not watching"
dim "  especially when you're not watching"

# ── 4. verification ───────────────────────────────────────────────────────────
step "4/4" "verification"
say "waiting for the service to collect its thoughts ..."
sleep 2

if systemctl is-active --quiet system-dashboard; then
    ok "service is running"
else
    fail "service failed to start"
    warn "check what went wrong:"
    warn "  sudo journalctl -u system-dashboard -n 30"
    exit 1
fi

# Quick API health check
say "checking that the API responds ..."
if curl -sf http://localhost:8100/api/metrics -o /dev/null 2>/dev/null; then
    ok "API is responding"
else
    warn "API not responding yet — may need a few more seconds"
    warn "try: curl -s http://localhost:8100/api/metrics | head -c 200"
fi

# Gather access info
IP=$(hostname -I 2>/dev/null | awk '{print $1}' || echo "unknown")

printf "\n"
printf "${DIM}  ------------------------------------------------------${RESET}\n"
printf "${BOLD}${TEAL}  READY${RESET}\n"
printf "\n"
printf "  ${TEAL}Browser UI:${RESET}\n"
printf "    ${DIM}http://localhost${RESET}\n"
if [ "$IP" != "unknown" ] && [ -n "$IP" ]; then
printf "    ${DIM}http://${IP}${RESET}\n"
fi
printf "\n"
printf "  ${TEAL}Terminal UI:${RESET}\n"
printf "    ${DIM}python3 $DIR/tui.py${RESET}\n"
printf "\n"
printf "  ${TEAL}Service management:${RESET}\n"
printf "    ${DIM}sudo systemctl status system-dashboard${RESET}\n"
printf "    ${DIM}sudo systemctl restart system-dashboard${RESET}\n"
printf "    ${DIM}sudo journalctl -u system-dashboard -f${RESET}\n"
printf "\n"
printf "${DIM}  the machine is now watching itself.${RESET}\n"
printf "${DIM}  whether you watch it watching itself is up to you.${RESET}\n"
printf "\n"
