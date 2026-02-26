#!/usr/bin/env bash
# CRUCIBLE — removal script
#
# Undoes what setup.sh did.
# Stops and removes the systemd service, nginx config, and venv.
# Does not delete your project files. That part is on you.
#
# Run:
#   bash remove.sh

set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"

# ── colours ───────────────────────────────────────────────────────────────────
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
step() { printf "\n${BOLD}${TEAL}[%s]${RESET} %s\n" "$1" "$2"; }

printf "\n"
printf "${BOLD}${TEAL}  CRUCIBLE${RESET}${DIM} — the machine goes quiet${RESET}\n"
printf "${DIM}  ------------------------------------------------------${RESET}\n"
printf "${DIM}  removing system monitoring. the void returns to silence.${RESET}\n"
printf "\n"

# ── 1. systemd service ────────────────────────────────────────────────────────
step "1/3" "systemd service"

if systemctl is-active --quiet shoggoth-stats 2>/dev/null; then
    say "stopping service ..."
    sudo systemctl stop shoggoth-stats
    ok "service stopped"
else
    warn "service was not running (already quiet)"
fi

if systemctl is-enabled --quiet shoggoth-stats 2>/dev/null; then
    say "disabling service ..."
    sudo systemctl disable shoggoth-stats
    ok "service disabled"
fi

if [ -f /etc/systemd/system/shoggoth-stats.service ]; then
    say "removing service file ..."
    sudo rm /etc/systemd/system/shoggoth-stats.service
    sudo systemctl daemon-reload
    ok "service file removed"
else
    warn "service file not found — nothing to remove"
fi

# ── 2. nginx ──────────────────────────────────────────────────────────────────
step "2/3" "nginx"

if [ -L /etc/nginx/sites-enabled/shoggoth-stats ]; then
    say "removing nginx symlink ..."
    sudo rm /etc/nginx/sites-enabled/shoggoth-stats
    ok "symlink removed"
else
    warn "nginx symlink not found — skipping"
fi

if [ -f /etc/nginx/sites-available/shoggoth-stats ]; then
    say "removing nginx config ..."
    sudo rm /etc/nginx/sites-available/shoggoth-stats
    ok "nginx config removed"
else
    warn "nginx config not found — skipping"
fi

say "restoring default nginx site ..."
if [ -f /etc/nginx/sites-available/default ]; then
    sudo ln -sf /etc/nginx/sites-available/default /etc/nginx/sites-enabled/default
    ok "default site restored"
else
    warn "no default nginx site found — you may need to reconfigure nginx manually"
fi

say "reloading nginx ..."
sudo systemctl reload nginx
ok "nginx reloaded"

# ── 3. venv ───────────────────────────────────────────────────────────────────
step "3/3" "virtual environment"

if [ -d "$DIR/venv" ]; then
    say "removing venv ..."
    rm -rf "$DIR/venv"
    ok "venv removed"
else
    warn "venv not found — skipping"
fi

printf "\n"
printf "${DIM}  ------------------------------------------------------${RESET}\n"
printf "${BOLD}${TEAL}  DONE${RESET}\n"
printf "\n"
printf "  ${DIM}The service is gone. nginx is quiet. The venv is ash.${RESET}\n"
printf "  ${DIM}Project files in $DIR are untouched.${RESET}\n"
printf "  ${DIM}Delete the directory yourself if you want the full ritual.${RESET}\n"
printf "\n"
