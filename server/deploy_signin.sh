#!/usr/bin/env bash
# =============================================================================
# deploy_signin.sh - add sign-in, owners and shared canvases (the owner website)
# to a Doobit server that already has board registration (deploy_v2.sh).
#
# Run as your normal user (it uses sudo where needed), NOT as root, on the Pi that
# pi_setup.sh built. Every step prints WHY it exists, then PASS or FAIL.
# The first FAIL stops the script and says what to do next. Nothing live is touched
# until the new code has passed its tests AND has upgraded a COPY of your real board
# database; if the new version misbehaves after the swap, the previous code is put
# back automatically.
#
#   ~/doobit-refactor.zip      the new code (AFL + NBA + registration + sign-in + canvases)
#
# What it changes on the Pi:
#   /opt/doobit                       new code (backed up first)
#   /var/lib/doobit/doobit.db         the board database gains tables for owners, sessions,
#                                     sign-in codes, canvases and invites (backed up first;
#                                     existing boards are untouched)
# It does NOT touch: the systemd unit, the drop-in from deploy_v2.sh, cloudflared, the
# flasher, or any firmware. No new hostname, port or DNS record is needed: the website
# is served by the same service at https://led.thedoobitproject.com/app/
#
# Usage:
#   ./deploy_signin.sh                 run every phase in order
#   ./deploy_signin.sh --list          list the phases
#   ./deploy_signin.sh --only stage    run one phase (safe to re-run)
#   ./deploy_signin.sh --from swap     run from a phase to the end (resume after a fix)
#   ./deploy_signin.sh --rollback      put the previous CODE back by hand (data is kept)
#
# Settings can be overridden with environment variables, e.g.  PORT=8001 ./deploy_signin.sh
#   ZIP  APP_DIR  PORT  PUBLIC_URL  BACKUP_DIR
# =============================================================================
set -Eeuo pipefail

ZIP="${ZIP:-$HOME/doobit-refactor.zip}"
APP_DIR="${APP_DIR:-/opt/doobit}"
PORT="${PORT:-8000}"
PUBLIC_URL="${PUBLIC_URL:-https://led.thedoobitproject.com}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/doobit}"
STAGE="${STAGE:-/var/tmp/doobit-stage}"
SVC_USER="doobit"
STATE_DIR="/var/lib/doobit"                       # = StateDirectory=doobit (set up by deploy_v2.sh)
DB_FILE="$STATE_DIR/doobit.db"
DROPIN="/etc/systemd/system/doobit.service.d/v2.conf"
PHASES=(preflight stage swap restart verify)

# --- tiny UI helpers (same as deploy_v2.sh) -----------------------------------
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

as_user() {
  local user="$1"; shift
  if [[ $EUID -eq 0 ]]; then runuser -u "$user" -- "$@"; else sudo -u "$user" "$@"; fi
}

# Run a command as the service user from inside a directory (the app folder is closed to everyone else).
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

run_v1_checks() {   # $1 = base URL, $2 = league
  local out
  out="$(in_dir "$APP_DIR" "$APP_DIR/.venv/bin/python" tools/check_endpoint.py "$1" --league "$2" 2>&1)" || true
  if grep -q "14/14 checks passed" <<<"$out"; then
    pass "14/14 $2 checks against $1 (existing boards unaffected)"
    return 0
  fi
  printf '%s\n' "$out" | sed 's/^/         /'
  return 1
}

run_tool_checks() {   # $1 = script (check_v2.py | check_v3.py), $2 = base URL, $3 = what it covers
  local out
  if out="$(in_dir "$APP_DIR" "$APP_DIR/.venv/bin/python" "tools/$1" "$2" 2>&1)"; then
    pass "$(tail -n 1 <<<"$out") ($3 at $2)"
    return 0
  fi
  printf '%s\n' "$out" | sed 's/^/         /'
  return 1
}

latest_backup() { ls -1t "$BACKUP_DIR"/doobit-code-*.tgz 2>/dev/null | head -1 || true; }

# Put the newest CODE backup back and restart. The database is not touched: the new
# tables are additive, so the previous release simply ignores them.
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
  pass "previous code is running again (boards and canvases are kept in $DB_FILE)"
}

abort_with_rollback() {
  warn "$1; rolling back"
  do_rollback
  fail "$2 (rolled back, the previous version is serving again)" "paste me the check output above"
}

# =============================================================================
phase_preflight() {
  phase "1/5  Is it safe to start?"
  why "Confirms the server is healthy and board registration is already live BEFORE we change anything."

  [[ "$($SUDO systemctl is-active doobit 2>/dev/null)" == "active" ]] \
    || fail "the doobit service is not running" "paste me: sudo journalctl -u doobit -n 40 --no-pager"
  [[ "$(http_code "http://127.0.0.1:$PORT/v1/leagues")" == "200" ]] \
    || fail "the server does not answer on port $PORT"
  pass "doobit is running and answering on 127.0.0.1:$PORT"

  $SUDO test -f "$DROPIN" \
    || fail "$DROPIN is missing: board registration (deploy_v2.sh) is not installed" "run ./deploy_v2.sh first"
  $SUDO test -f "$DB_FILE" \
    || fail "$DB_FILE is missing" "run ./deploy_v2.sh first, and enrol a board"
  pass "board registration is installed (drop-in and database present)"

  [[ -f "$ZIP" ]] || fail "missing $ZIP" "copy the new doobit-refactor.zip to this Pi first (see the instructions)"
  local listing missing="" f
  listing="$(unzip -l "$ZIP")"
  for f in doobit/devices/api.py doobit/devices/owners.py doobit/devices/canvases.py doobit/devices/web/app.js \
           doobit/devices/web/index.html doobit/tools/check_v3.py; do
    grep -q "$f" <<<"$listing" || missing="$missing $f"
  done
  [[ -z "$missing" ]] || fail "$ZIP is missing:$missing" "you probably copied an older zip; send the newest one"
  pass "zip contains the sign-in, owner and canvas code"

  local free_mb
  free_mb="$(df -Pm "$(dirname "$APP_DIR")" | awk 'NR==2 {print $4}')"
  [[ "$free_mb" -ge 300 ]] || fail "only ${free_mb} MB free" "free some space first (sudo apt-get clean)"
  pass "${free_mb} MB free"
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
  pass "dependencies up to date in the existing virtualenv (this release adds none)"

  why "Unit tests, run as the service user with the real virtualenv: sign-in codes, sessions, canvases, invites, rate limits, and that v1 and registration still work."
  local out
  out="$(in_dir "$STAGE" "$APP_DIR/.venv/bin/python" -m unittest discover -s tests -t . 2>&1)" \
    || fail "unit tests failed. The live server was NOT touched." "paste me this output: ${out//$'\n'/ | }"
  pass "unit tests: $(tail -n 3 <<<"$out" | tr '\n' ' ')"

  why "Dress rehearsal: upgrade a COPY of your real board database with the new code. If the upgrade cannot run on your real data, you find out here, not on the live file."
  local copy="$STATE_DIR/upgrade-test.db" before after expected
  $SUDO rm -f "$copy" "$copy-wal" "$copy-shm"
  in_dir "$STAGE" "$APP_DIR/.venv/bin/python" -B -I -c \
    'import sqlite3, sys; s = sqlite3.connect(sys.argv[1]); d = sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()' \
    "$DB_FILE" "$copy"
  before="$(in_dir "$STAGE" "$APP_DIR/.venv/bin/python" -B -I -c 'import sqlite3, sys; print(sqlite3.connect(sys.argv[1]).execute("SELECT COUNT(*) FROM devices").fetchone()[0])' "$copy")"
  in_dir "$STAGE" "$APP_DIR/.venv/bin/python" -B -c \
    'import sys; from devices.store import DeviceStore; s = DeviceStore(sys.argv[1]); s.count(); s.close()' "$copy" \
    || { $SUDO rm -f "$copy" "$copy-wal" "$copy-shm"; fail "the new code could not upgrade a copy of your database. The live server was NOT touched." "paste me the error above"; }
  after="$(in_dir "$STAGE" "$APP_DIR/.venv/bin/python" -B -I -c 'import sqlite3, sys; print(sqlite3.connect(sys.argv[1]).execute("SELECT COUNT(*) FROM devices").fetchone()[0])' "$copy")"
  expected="$(in_dir "$STAGE" "$APP_DIR/.venv/bin/python" -B -c 'from devices.store import MIGRATIONS; print(len(MIGRATIONS))')"
  local version
  version="$(in_dir "$STAGE" "$APP_DIR/.venv/bin/python" -B -I -c 'import sqlite3, sys; print(sqlite3.connect(sys.argv[1]).execute("PRAGMA user_version").fetchone()[0])' "$copy")"
  $SUDO rm -f "$copy" "$copy-wal" "$copy-shm"
  [[ "$before" == "$after" ]] || fail "the upgrade changed the board count ($before -> $after) on the copy. The live server was NOT touched."
  [[ "$version" == "$expected" ]] || fail "the copy ended at schema $version, expected $expected. The live server was NOT touched."
  pass "a copy of your database upgraded cleanly (schema $version, $after board(s) intact)"
}

# =============================================================================
phase_swap() {
  phase "3/5  Swap in the new code"
  why "Keeps a backup of the working version and of the board database first, so one command can undo the code and you still hold a copy of the data."

  $SUDO test -f "$STAGE/app.py" || fail "nothing staged" "run: ./deploy_signin.sh --only stage"

  $SUDO mkdir -p "$BACKUP_DIR"
  local stamp backup
  stamp="$(date +%Y%m%d-%H%M%S)"
  backup="$BACKUP_DIR/doobit-code-$stamp.tgz"
  $SUDO tar -czf "$backup" --exclude='.venv' --exclude='__pycache__' \
    -C "$(dirname "$APP_DIR")" "$(basename "$APP_DIR")"
  $SUDO chmod 600 "$backup"
  pass "code backup saved: $backup"
  ls -1t "$BACKUP_DIR"/doobit-code-*.tgz | tail -n +4 | while read -r old; do $SUDO rm -f "$old"; done   # keep the newest 3

  local tmp="$STATE_DIR/backup.tmp" dest="$BACKUP_DIR/doobit-db-$stamp.db"
  in_dir "$APP_DIR" "$APP_DIR/.venv/bin/python" -B -I -c \
    'import sqlite3, sys; s = sqlite3.connect(sys.argv[1]); d = sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()' \
    "$DB_FILE" "$tmp"
  $SUDO mv "$tmp" "$dest"
  $SUDO chown root:root "$dest"
  $SUDO chmod 600 "$dest"
  ls -1t "$BACKUP_DIR"/doobit-db-*.db | tail -n +4 | while read -r old; do $SUDO rm -f "$old"; done
  pass "database backup saved: $dest"

  $SUDO cp -a "$STAGE/." "$APP_DIR/"
  $SUDO chown -R root:"$SVC_USER" "$APP_DIR"
  $SUDO chmod -R g+rX,o-rwx "$APP_DIR"
  $SUDO rm -rf "$STAGE"
  $SUDO test -f "$APP_DIR/devices/api.py" || fail "the new files are not in $APP_DIR after the copy"
  pass "new code in place (the running server still holds the old code until it restarts)"
}

# =============================================================================
phase_restart() {
  phase "4/5  Restart and check everything"
  why "Only a restart makes gunicorn load the new code (and upgrade the database). If anything below fails, the old code is restored automatically."

  $SUDO systemctl restart doobit
  if ! wait_for_local; then
    warn "service did not come up with the new code; rolling back"
    do_rollback
    fail "the new version would not start (rolled back, the previous version is serving again)" \
         "paste me: sudo journalctl -u doobit -n 60 --no-pager"
  fi
  pass "service restarted with the new code"

  why "Boards already in the field use the v1 URLs and the v2 token. They must behave exactly as before."
  run_v1_checks "http://127.0.0.1:$PORT" afl \
    || abort_with_rollback "afl checks failed" "afl checks failed on the new version"
  if [[ "$(http_code "http://127.0.0.1:$PORT/v1/nba/state")" == "503" ]]; then
    warn "nba has no game to show right now (offseason or ESPN down), nba checks skipped"
  else
    run_v1_checks "http://127.0.0.1:$PORT" nba \
      || abort_with_rollback "nba checks failed" "nba checks failed on the new version"
  fi
  run_tool_checks check_v2.py "http://127.0.0.1:$PORT" "enrol + frame" \
    || abort_with_rollback "v2 registration checks failed" "the v2 registration checks failed on the new version"

  why "The new part. A throwaway board presses BOOT, a browser reads the code off its frame and signs in, then makes, shares, joins and deletes a canvas."
  run_tool_checks check_v3.py "http://127.0.0.1:$PORT" "sign-in, owners, canvases" \
    || abort_with_rollback "sign-in checks failed" "the sign-in checks failed on the new version"

  local version expected
  version="$($SUDO "$APP_DIR/.venv/bin/python" -B -I -c 'import sqlite3, sys; print(sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True).execute("PRAGMA user_version").fetchone()[0])' "$DB_FILE")"
  expected="$(in_dir "$APP_DIR" "$APP_DIR/.venv/bin/python" -B -c 'from devices.store import MIGRATIONS; print(len(MIGRATIONS))')"
  [[ "$version" == "$expected" ]] \
    || abort_with_rollback "database is at schema $version, expected $expected" "the live database did not upgrade"
  pass "live database is at schema $version"
}

# =============================================================================
phase_verify() {
  phase "5/5  End-to-end checks"
  why "Same sign-in checks, but through Cloudflare, i.e. exactly what your browser and boards hit. Proves the session cookie, the Origin check and the POSTs survive the tunnel."

  run_tool_checks check_v3.py "$PUBLIC_URL" "sign-in, owners, canvases" \
    || fail "sign-in checks failed through Cloudflare (they passed locally, so it is the tunnel/Cloudflare layer)" \
            "paste me the output above"
  run_tool_checks check_v2.py "$PUBLIC_URL" "enrol + frame" \
    || fail "v2 checks failed through Cloudflare" "paste me the output above"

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

  printf '\n%sSign-in and canvases are live.%s Remaining manual steps:\n' "$BOLD" "$OFF"
  info "1. In Brave, open $PUBLIC_URL/app/"
  info "   (turn Brave Shields off for this site if the page stays blank; it should not need to be)."
  info "2. Press and hold BOOT on your dev board for about 3 seconds, then let go."
  info "   The board shows 8 coloured blocks (4 across, 2 down). Tap the same colours on the page."
  info "3. Make a canvas, paint, Publish, then pick it in the board's dropdown."
  info "4. To share: Create link, and send it to your partner. They sign in with their own Doobit."
  info "5. Optional, in Cloudflare: a rate-limiting rule for POST /api/signin and /api/invites/redeem."
  info "6. To undo the code:  ./deploy_signin.sh --rollback   (boards, canvases and owners are kept)"
}

# =============================================================================
usage() { sed -n '2,35p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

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
  why "Puts the most recent code backup back and restarts the service. Boards, owners and canvases stay as they are."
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
