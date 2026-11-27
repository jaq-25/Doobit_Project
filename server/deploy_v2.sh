#!/usr/bin/env bash
# =============================================================================
# deploy_v2.sh - add board registration (/v2/enroll, /v2/frame) to a Doobit server
# that is already running.
#
# Run as your normal user (it uses sudo where needed), NOT as root, on the Pi that
# pi_setup.sh built. Every step prints WHY it exists, then PASS or FAIL.
# The first FAIL stops the script and says what to do next. Nothing live is touched
# until the new code has passed its tests, and if the new version misbehaves after
# the swap, the previous version is put back automatically.
#
#   ~/doobit-refactor.zip      the new code (AFL + NBA + board registration)
#
# What it changes on the Pi:
#   /opt/doobit                       new code (backed up first)
#   /var/lib/doobit/doobit.db         NEW: the board database, owned by the service user,
#                                     outside the code folder so a rollback never touches it
#   doobit.service.d/v2.conf          NEW: lets the service write that one folder, and
#                                     sets the database path and what new boards show
#   /usr/local/bin/doobit-devices     NEW: list / retarget / revoke boards (see the end)
#
# Usage:
#   ./deploy_v2.sh                 run every phase in order
#   ./deploy_v2.sh --list          list the phases
#   ./deploy_v2.sh --only stage    run one phase (safe to re-run)
#   ./deploy_v2.sh --from swap     run from a phase to the end (resume after a fix)
#   ./deploy_v2.sh --rollback      put the previous CODE back by hand (boards stay registered)
#
# Settings can be overridden with environment variables, e.g.  PORT=8001 ./deploy_v2.sh
#   ZIP  APP_DIR  PORT  PUBLIC_URL  BACKUP_DIR  DEFAULT_TARGET (what a new board shows; league:afl)
# =============================================================================
set -Eeuo pipefail

ZIP="${ZIP:-$HOME/doobit-refactor.zip}"
APP_DIR="${APP_DIR:-/opt/doobit}"
PORT="${PORT:-8000}"
PUBLIC_URL="${PUBLIC_URL:-https://led.thedoobitproject.com}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/doobit}"
DEFAULT_TARGET="${DEFAULT_TARGET:-league:afl}"
STAGE="${STAGE:-/var/tmp/doobit-stage}"
SVC_USER="doobit"
STATE_DIR="/var/lib/doobit"                       # = StateDirectory=doobit in the unit drop-in
DB_FILE="$STATE_DIR/doobit.db"
DROPIN_DIR="/etc/systemd/system/doobit.service.d"
WRAPPER="/usr/local/bin/doobit-devices"
PHASES=(preflight stage swap restart verify)

# --- tiny UI helpers (same as deploy_nba.sh) ----------------------------------
if [[ -t 1 ]]; then
  BOLD=$'\e[1m'; GREEN=$'\e[32m'; RED=$'\e[31m'; YELLOW=$'\e[33m'; OFF=$'\e[0m'
else
  BOLD=""; GREEN=""; RED=""; YELLOW=""; OFF=""
fi
phase() { printf '\n%s== %s ==%s\n' "$BOLD" "$1" "$OFF"; }
why()   { printf '   WHY:  %s\n' "$1"; }
info()  { printf '         %s\n' "$1"; }
pass()  { printf '   %sPASS%s  %s\n' "$GREEN" "$OFF" "$1"; }
warn()  { printf '   %sWARN%s  %s\n' "$YELLOW" "$OFF" "$1"; }
fail()  {
  printf '   %sFAIL%s  %s\n' "$RED" "$OFF" "$1" >&2
  if [[ -n "${2:-}" ]]; then printf '   NEXT: %s\n' "$2" >&2; fi
  exit 1
}
trap 'printf "   %sFAIL%s  unexpected error on line %s (command: %s)\n" "$RED" "$OFF" "$LINENO" "$BASH_COMMAND" >&2' ERR

if [[ $EUID -eq 0 ]]; then SUDO=""; else SUDO="sudo"; fi

# Run a command as another user, working from the current directory.
as_user() {
  local user="$1"; shift
  if [[ $EUID -eq 0 ]]; then runuser -u "$user" -- "$@"; else sudo -u "$user" "$@"; fi
}

# Run a command as the service user from inside a directory. The cd must happen AS that
# user: the app directory is closed to everyone else, so a cd in your own shell is refused.
in_dir() {
  local dir="$1"; shift
  as_user "$SVC_USER" env PYTHONDONTWRITEBYTECODE=1 \
    sh -c 'cd "$1" && shift && exec "$@"' _ "$dir" "$@"
}

http_code() { curl -s -o /dev/null -m 10 -w '%{http_code}' "$1" || true; }

wait_for_local() {
  for _ in $(seq 1 15); do
    if [[ "$(http_code "http://127.0.0.1:$PORT/v1/leagues")" == "200" ]]; then return 0; fi
    sleep 2
  done
  return 1
}

# Black-box checks of a RUNNING server for one league (the existing v1 tool). $1 = base URL, $2 = league.
run_v1_checks() {
  local out
  out="$(in_dir "$APP_DIR" "$APP_DIR/.venv/bin/python" tools/check_endpoint.py "$1" --league "$2" 2>&1)" || true
  if grep -q "14/14 checks passed" <<<"$out"; then
    pass "14/14 $2 checks against $1 (existing boards unaffected)"
    return 0
  fi
  printf '%s\n' "$out" | sed 's/^/         /'
  return 1
}

# Black-box checks of the new v2 endpoints. $1 = base URL. Enrols one throwaway board per run.
run_v2_checks() {
  local out
  if out="$(in_dir "$APP_DIR" "$APP_DIR/.venv/bin/python" tools/check_v2.py "$1" 2>&1)"; then
    pass "$(tail -n 1 <<<"$out") (enrol + frame at $1)"
    return 0
  fi
  printf '%s\n' "$out" | sed 's/^/         /'
  return 1
}

latest_backup() { ls -1t "$BACKUP_DIR"/doobit-code-*.tgz 2>/dev/null | head -1 || true; }

# Put the newest CODE backup back and restart. The board database is not touched.
do_rollback() {
  local backup
  backup="$(latest_backup)"
  [[ -n "$backup" ]] || fail "no backup found in $BACKUP_DIR" "nothing to roll back to"
  info "restoring $backup"
  $SUDO tar -xzf "$backup" -C "$(dirname "$APP_DIR")"
  $SUDO chown -R root:"$SVC_USER" "$APP_DIR"
  $SUDO chmod -R g+rX,o-rwx "$APP_DIR"
  $SUDO systemctl restart doobit
  wait_for_local || fail "service did not answer after the rollback" \
    "paste me: sudo journalctl -u doobit -n 40 --no-pager"
  pass "previous code is running again (registered boards are kept in $DB_FILE)"
}

# After a failed v2 check: put the old code back, then stop with a clear message.
abort_with_rollback() {
  warn "$1; rolling back"
  do_rollback
  fail "$2 (rolled back, the previous version is serving again)" "paste me the check output above"
}

# =============================================================================
phase_preflight() {
  phase "1/5  Is it safe to start?"
  why "Confirms the server is healthy BEFORE we change anything, so any later problem is ours, not pre-existing."

  [[ "$($SUDO systemctl is-active doobit 2>/dev/null)" == "active" ]] \
    || fail "the doobit service is not running" "paste me: sudo journalctl -u doobit -n 40 --no-pager"
  [[ "$(http_code "http://127.0.0.1:$PORT/v1/leagues")" == "200" ]] \
    || fail "the server does not answer on port $PORT"
  pass "doobit is running and answering on 127.0.0.1:$PORT"

  [[ -f "$ZIP" ]] || fail "missing $ZIP" "copy the new doobit-refactor.zip to this Pi first (see the instructions)"
  local listing missing=""
  listing="$(unzip -l "$ZIP")"
  for f in doobit/devices/routes.py doobit/devices/store.py doobit/tools/check_v2.py doobit/tools/devicectl.py; do
    grep -q "$f" <<<"$listing" || missing="$missing $f"
  done
  [[ -z "$missing" ]] || fail "$ZIP is missing:$missing" "you probably copied an older zip; send the newest one"
  pass "zip contains the board-registration code"

  local free_mb
  free_mb="$(df -Pm "$(dirname "$APP_DIR")" | awk 'NR==2 {print $4}')"
  [[ "$free_mb" -ge 300 ]] || fail "only ${free_mb} MB free" "free some space first (sudo apt-get clean)"
  pass "${free_mb} MB free"

  why "The database folder is created by systemd (StateDirectory=), which needs systemd 235 or newer."
  local sd
  sd="$(systemctl --version 2>/dev/null || true)"
  sd="$(awk 'NR==1 {print $2}' <<<"$sd")"
  [[ "$sd" =~ ^[0-9]+$ && "$sd" -ge 235 ]] \
    || fail "cannot confirm systemd >= 235 (found '${sd:-nothing}')" "paste me: systemctl --version"
  pass "systemd $sd"

  why "Boards are stored in SQLite, which ships with Python. Check the virtualenv's copy is recent enough."
  $SUDO test -x "$APP_DIR/.venv/bin/python" \
    || fail "no virtualenv at $APP_DIR/.venv" "do NOT re-run pi_setup.sh yet; paste me: sudo ls -la $APP_DIR"
  local sq
  sq="$($SUDO "$APP_DIR/.venv/bin/python" -c 'import sqlite3; print(sqlite3.sqlite_version)' 2>&1)" \
    || fail "sqlite3 is not usable from the virtualenv: $sq"
  $SUDO "$APP_DIR/.venv/bin/python" -c 'import sqlite3, sys; sys.exit(0 if sqlite3.sqlite_version_info >= (3, 8, 2) else 1)' \
    || fail "SQLite $sq is too old (need 3.8.2+)"
  pass "SQLite $sq"
}

# =============================================================================
phase_stage() {
  phase "2/5  Test the new code on the side"
  why "The new code is unpacked and tested in a scratch folder. The live server keeps running the old code meanwhile, so a failure here costs nothing."

  id "$SVC_USER" >/dev/null 2>&1 || fail "user '$SVC_USER' does not exist" "run pi_setup.sh first"

  $SUDO rm -rf "$STAGE" "$STAGE.zip"
  $SUDO mkdir -p "$STAGE"
  $SUDO unzip -q "$ZIP" -d "$STAGE.zip"
  $SUDO cp -a "$STAGE.zip/doobit/." "$STAGE/"
  $SUDO rm -rf "$STAGE.zip"
  $SUDO chown -R root:"$SVC_USER" "$STAGE"
  $SUDO chmod -R g+rX,o-rwx "$STAGE"
  pass "unpacked to $STAGE"

  $SUDO "$APP_DIR/.venv/bin/pip" install -q -r "$STAGE/requirements.txt"
  pass "dependencies up to date in the existing virtualenv (v2 adds none)"

  why "Unit tests, run as the service user with the real virtualenv: token handling, rate limits, the database, and that v1 still works."
  local out
  out="$(in_dir "$STAGE" "$APP_DIR/.venv/bin/python" -m unittest discover -s tests -t . 2>&1)" \
    || fail "unit tests failed. The live server was NOT touched." "paste me this output: ${out//$'\n'/ | }"
  pass "unit tests: $(tail -n 3 <<<"$out" | tr '\n' ' ')"
}

# =============================================================================
phase_swap() {
  phase "3/5  Swap in the new code"
  why "Keeps a backup of the working version first, so one command can undo everything."

  $SUDO test -f "$STAGE/app.py" || fail "nothing staged" "run: ./deploy_v2.sh --only stage"

  $SUDO mkdir -p "$BACKUP_DIR"
  local stamp backup
  stamp="$(date +%Y%m%d-%H%M%S)"
  backup="$BACKUP_DIR/doobit-code-$stamp.tgz"
  $SUDO tar -czf "$backup" --exclude='.venv' --exclude='__pycache__' \
    -C "$(dirname "$APP_DIR")" "$(basename "$APP_DIR")"
  $SUDO chmod 600 "$backup"
  pass "code backup saved: $backup"
  ls -1t "$BACKUP_DIR"/doobit-code-*.tgz | tail -n +4 | while read -r old; do $SUDO rm -f "$old"; done   # keep the newest 3

  if $SUDO test -f "$DB_FILE"; then
    why "Boards are already registered, so take a safe copy of the database too (consistent even while the server runs)."
    local tmp="$STATE_DIR/backup.tmp" dest="$BACKUP_DIR/doobit-db-$stamp.db"
    in_dir "$APP_DIR" "$APP_DIR/.venv/bin/python" -B -I -c \
      'import sqlite3, sys; s = sqlite3.connect(sys.argv[1]); d = sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()' \
      "$DB_FILE" "$tmp"
    $SUDO mv "$tmp" "$dest"
    $SUDO chown root:root "$dest"
    $SUDO chmod 600 "$dest"
    ls -1t "$BACKUP_DIR"/doobit-db-*.db | tail -n +4 | while read -r old; do $SUDO rm -f "$old"; done
    pass "database backup saved: $dest"
  else
    info "no board database yet (first deploy), nothing to back up"
  fi

  why "The service runs with a read-only filesystem on purpose. This one drop-in opens ONLY $STATE_DIR for writing and tells the app where its database is."
  $SUDO mkdir -p "$DROPIN_DIR"
  $SUDO tee "$DROPIN_DIR/v2.conf" >/dev/null <<EOF
# Added by deploy_v2.sh. Remove this file (and restart) to switch board registration off.
[Service]
StateDirectory=doobit
StateDirectoryMode=0750
UMask=0077
Environment=DOOBIT_DB=$DB_FILE
Environment=DOOBIT_DEFAULT_TARGET=$DEFAULT_TARGET
EOF
  $SUDO systemctl daemon-reload
  pass "service drop-in installed ($DROPIN_DIR/v2.conf)"

  $SUDO tee "$WRAPPER" >/dev/null <<EOF
#!/bin/sh
# Installed by deploy_v2.sh: runs tools/devicectl.py as the service user, on the real database.
exec sudo -u $SVC_USER env DOOBIT_DB=$DB_FILE \\
  sh -c 'cd "$APP_DIR" && exec .venv/bin/python -B -I tools/devicectl.py "\$@"' _ "\$@"
EOF
  $SUDO chmod 755 "$WRAPPER"
  pass "installed $WRAPPER (try: doobit-devices list)"

  $SUDO cp -a "$STAGE/." "$APP_DIR/"
  $SUDO chown -R root:"$SVC_USER" "$APP_DIR"
  $SUDO chmod -R g+rX,o-rwx "$APP_DIR"
  $SUDO rm -rf "$STAGE"
  $SUDO test -f "$APP_DIR/devices/routes.py" || fail "the v2 files are not in $APP_DIR after the copy"
  pass "new code in place (the running server still holds the old code until it restarts)"
}

# =============================================================================
phase_restart() {
  phase "4/5  Restart and check everything"
  why "Only a restart makes gunicorn load the new code. If anything below fails, the old version is restored automatically."

  $SUDO systemctl restart doobit
  if ! wait_for_local; then
    warn "service did not come up with the new code; rolling back"
    do_rollback
    fail "the new version would not start (rolled back, the previous version is serving again)" \
         "paste me: sudo journalctl -u doobit -n 60 --no-pager"
  fi
  pass "service restarted with the new code"

  why "Boards already in the field use the v1 URLs. They must behave exactly as before."
  run_v1_checks "http://127.0.0.1:$PORT" afl \
    || abort_with_rollback "afl checks failed" "afl checks failed on the new version"
  if [[ "$(http_code "http://127.0.0.1:$PORT/v1/nba/state")" == "503" ]]; then
    warn "nba has no game to show right now (offseason or ESPN down), nba checks skipped"
  else
    run_v1_checks "http://127.0.0.1:$PORT" nba \
      || abort_with_rollback "nba checks failed" "nba checks failed on the new version"
  fi

  why "The new part: a board enrols, gets a token, and is only served when it presents it. Also proves the service can write its database."
  run_v2_checks "http://127.0.0.1:$PORT" \
    || abort_with_rollback "v2 checks failed" "the v2 checks failed on the new version"

  local owner
  owner="$($SUDO stat -c '%U:%G %a' "$DB_FILE" 2>/dev/null || echo missing)"
  [[ "$owner" == "$SVC_USER:$SVC_USER 600" ]] \
    || abort_with_rollback "database is '$owner', expected '$SVC_USER:$SVC_USER 600'" "the database has the wrong owner or permissions"
  pass "database $DB_FILE exists, owned by $SVC_USER, readable by nobody else"
}

# =============================================================================
phase_verify() {
  phase "5/5  End-to-end checks"
  why "Same v2 checks, but through Cloudflare, i.e. exactly what your boards will hit. Proves the token header and POST survive the tunnel."

  run_v2_checks "$PUBLIC_URL" \
    || fail "v2 checks failed through Cloudflare (they passed locally, so it is the tunnel/Cloudflare layer)" \
            "paste me the output above"

  why "Boards still running the OLD firmware use a different URL. It must keep working."
  [[ "$(http_code "$PUBLIC_URL/afl/matchup")" == "200" ]] \
    || fail "legacy /afl/matchup is not answering 200" "paste me: curl -si $PUBLIC_URL/afl/matchup | head -20"
  pass "legacy /afl/matchup still answers (field boards unaffected)"

  why "'enabled' means it starts by itself after a power cut."
  local unit
  for unit in doobit cloudflared tailscaled; do
    [[ "$($SUDO systemctl is-enabled "$unit" 2>/dev/null)" == "enabled" ]] \
      || fail "$unit is not enabled at boot" "run: sudo systemctl enable $unit"
    [[ "$($SUDO systemctl is-active "$unit" 2>/dev/null)" == "active" ]] \
      || fail "$unit is not running" "paste me: sudo journalctl -u $unit -n 40 --no-pager"
  done
  pass "doobit, cloudflared and tailscaled are enabled and running"

  printf '\n%sBoard registration is live.%s Remaining manual steps:\n' "$BOLD" "$OFF"
  info "1. On your laptop: flash doobit_firmware_v2 to the dev board (Arduino IDE)."
  info "   Serial monitor should show 'Enrolled as a new device', then 'Payload Received'."
  info "2. On the Pi:  doobit-devices list          (your board appears with an 8-letter id)"
  info "               doobit-devices target <id> league:nba"
  info "3. Optional, in the Cloudflare dashboard: add a rate-limiting rule for POST /v2/enroll"
  info "   (the app already limits it, this stops floods before they reach the Pi)."
  info "4. To undo the code:  ./deploy_v2.sh --rollback   (registered boards are kept)"
}

# =============================================================================
usage() { sed -n '2,32p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

only=""; from=""; rollback=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --only) only="${2:-}"; shift 2 ;;
    --from) from="${2:-}"; shift 2 ;;
    --rollback) rollback=1; shift ;;
    --list) printf '%s\n' "${PHASES[@]}"; exit 0 ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'unknown option: %s\n' "$1" >&2; usage; exit 2 ;;
  esac
done

valid() { local p; for p in "${PHASES[@]}"; do [[ "$p" == "$1" ]] && return 0; done; return 1; }
if [[ -n "$only" ]] && ! valid "$only"; then printf 'unknown phase: %s\n' "$only" >&2; exit 2; fi
if [[ -n "$from" ]] && ! valid "$from"; then printf 'unknown phase: %s\n' "$from" >&2; exit 2; fi

if [[ $EUID -ne 0 ]]; then sudo -v || fail "sudo is required"; fi

if [[ "$rollback" -eq 1 ]]; then
  phase "Rollback"
  why "Puts the most recent code backup back and restarts the service. Registered boards stay registered."
  do_rollback
  printf '\n%sDone.%s\n' "$BOLD" "$OFF"
  exit 0
fi

started=0; [[ -z "$from" ]] && started=1
for p in "${PHASES[@]}"; do
  if [[ -n "$only" ]]; then
    [[ "$p" == "$only" ]] || continue
  else
    [[ "$p" == "$from" ]] && started=1
    [[ "$started" -eq 1 ]] || continue
  fi
  "phase_$p"
done
printf '\n%sDone.%s\n' "$BOLD" "$OFF"
