#!/usr/bin/env bash
# =============================================================================
# deploy_nba.sh - add the NBA to a Doobit server that is already running.
#
# Run as your normal user (it uses sudo where needed), NOT as root, on the Pi that
# pi_setup.sh built. Every step prints WHY it exists, then PASS or FAIL.
# The first FAIL stops the script and says what to do next. Nothing live is touched
# until the new code has passed its tests, and if the new version misbehaves after
# the swap, the previous version is put back automatically.
#
#   ~/doobit-refactor.zip      the new code (AFL + NBA)
#   ~/recovery/doobit-old-app/app.py   optional: your old app, to prove AFL is unchanged
#
# Usage:
#   ./deploy_nba.sh                 run every phase in order
#   ./deploy_nba.sh --list          list the phases
#   ./deploy_nba.sh --only stage    run one phase (safe to re-run)
#   ./deploy_nba.sh --from swap     run from a phase to the end (resume after a fix)
#   ./deploy_nba.sh --rollback      put the previous version back by hand
#
# Settings can be overridden with environment variables, e.g.  PORT=8001 ./deploy_nba.sh
#   ZIP  BUNDLE  APP_DIR  PORT  PUBLIC_URL  BACKUP_DIR  SKIP_PARITY=1
# =============================================================================
set -Eeuo pipefail

ZIP="${ZIP:-$HOME/doobit-refactor.zip}"
BUNDLE="${BUNDLE:-$HOME/recovery}"
APP_DIR="${APP_DIR:-/opt/doobit}"
PORT="${PORT:-8000}"
PUBLIC_URL="${PUBLIC_URL:-https://led.thedoobitproject.com}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/doobit}"
SKIP_PARITY="${SKIP_PARITY:-0}"
STAGE="${STAGE:-/var/tmp/doobit-stage}"
ESPN_URL="${ESPN_URL:-https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard}"
SVC_USER="doobit"
LEAGUES=(afl nba)
PHASES=(preflight stage swap restart verify)

# --- tiny UI helpers (same as pi_setup.sh) -----------------------------------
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
  local i
  for i in $(seq 1 15); do
    if [[ "$(http_code "http://127.0.0.1:$PORT/v1/leagues")" == "200" ]]; then return 0; fi
    sleep 2
  done
  return 1
}

# Black-box checks of a RUNNING server for one league. $1 = base URL, $2 = league.
run_checks() {
  local out
  out="$(in_dir "$APP_DIR" "$APP_DIR/.venv/bin/python" tools/check_endpoint.py "$1" --league "$2" 2>&1)" || true
  if grep -q "14/14 checks passed" <<<"$out"; then
    pass "14/14 $2 checks against $1"
    return 0
  fi
  printf '%s\n' "$out" | sed 's/^/         /'
  return 1
}

# How many NBA games ESPN lists for today. Prints a number, "bad:<http code>" if ESPN refuses,
# or "bad" if the reply is not JSON. $1 (optional) = a YYYYMMDD date instead of today.
# (ESPN currently rejects date RANGES, so the app asks for one day at a time.)
espn_events() {
  local body code url="$ESPN_URL"
  body="$(mktemp)"
  [[ -z "${1:-}" ]] || url="$ESPN_URL?dates=$1"
  code="$(curl -s -m 15 -o "$body" -w '%{http_code}' "$url" || true)"
  if [[ "$code" == "200" ]]; then
    python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1])).get("events", [])))' "$body" 2>/dev/null || echo bad
  else
    echo "bad:$code"
  fi
  rm -f "$body"
}

# run_checks, except that an NBA 'no data' (HTTP 503) is accepted when ESPN genuinely lists
# no games: that is the offseason, not a bug.
run_league_checks() {
  local base="$1" league="$2"
  if [[ "$league" == "nba" && "$(http_code "$base/v1/nba/state")" == "503" && "$(espn_events)" == "0" ]]; then
    warn "nba: ESPN lists no games today and the app found none ahead, so the board has nothing to show yet (checks skipped)"
    return 0
  fi
  run_checks "$base" "$league"
}

latest_backup() { ls -1t "$BACKUP_DIR"/doobit-code-*.tgz 2>/dev/null | head -1 || true; }

# Put the newest backup back and restart. Used by --rollback and by the restart phase.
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
  pass "previous version is running again"
}

# =============================================================================
phase_preflight() {
  phase "1/5  Is it safe to start?"
  why "Confirms the AFL server is healthy BEFORE we change anything, so any later problem is ours, not pre-existing."

  [[ "$($SUDO systemctl is-active doobit 2>/dev/null)" == "active" ]] \
    || fail "the doobit service is not running" "paste me: sudo journalctl -u doobit -n 40 --no-pager"
  [[ "$(http_code "http://127.0.0.1:$PORT/v1/leagues")" == "200" ]] \
    || fail "the server does not answer on port $PORT"
  pass "doobit is running and answering on 127.0.0.1:$PORT"

  [[ -f "$ZIP" ]] || fail "missing $ZIP" "copy the new doobit-refactor.zip to this Pi first (see the instructions)"
  local listing
  listing="$(unzip -l "$ZIP")"
  if ! grep -q "doobit/providers/nba.py" <<<"$listing" || ! grep -q "doobit/data/nba_teams.py" <<<"$listing"; then
    fail "$ZIP does not contain the NBA files" "you probably copied the old zip; send the newest one"
  fi
  pass "zip contains the NBA provider and team data"

  local free_mb
  free_mb="$(df -Pm "$(dirname "$APP_DIR")" | awk 'NR==2 {print $4}')"
  [[ "$free_mb" -ge 300 ]] || fail "only ${free_mb} MB free" "free some space first (sudo apt-get clean)"
  pass "${free_mb} MB free"

  why "The NBA feed is ESPN. If THIS Pi cannot reach it, no amount of correct code will help, so test it now."
  local events dated
  events="$(espn_events)"
  case "$events" in
    bad:*) fail "ESPN answered HTTP '${events#bad:}' from this Pi" \
                "check the Pi has internet: curl -I https://site.api.espn.com ; if that works, paste me the output" ;;
    bad)   fail "ESPN returned something that is not JSON" "paste me: curl -s --compressed '$ESPN_URL' | head -c 300" ;;
  esac
  dated="$(espn_events "$(date -u -d yesterday +%Y%m%d)")"
  [[ "$dated" =~ ^[0-9]+$ ]] \
    || fail "ESPN refused a request for a single date (answer: $dated)" \
            "paste me: curl -s --compressed '$ESPN_URL?dates=$(date -u -d yesterday +%Y%m%d)' | head -c 300"
  if [[ "$events" -eq 0 ]]; then
    warn "ESPN reachable but lists 0 games today. Fine on a rest day or in the offseason; the app will look ahead for the next game."
  else
    pass "ESPN reachable: $events NBA games listed today ($dated yesterday)"
  fi
}

# =============================================================================
phase_stage() {
  phase "2/5  Test the new code on the side"
  why "The new code is unpacked and tested in a scratch folder. The live server keeps running the old code meanwhile, so a failure here costs nothing."

  id "$SVC_USER" >/dev/null 2>&1 || fail "user '$SVC_USER' does not exist" "run pi_setup.sh first"
  # The app and staging folders are closed to everyone but root and the service user, so test as root.
  $SUDO test -x "$APP_DIR/.venv/bin/python" \
    || fail "no virtualenv at $APP_DIR/.venv" "do NOT re-run pi_setup.sh yet; paste me: sudo ls -la $APP_DIR"

  $SUDO rm -rf "$STAGE" "$STAGE.zip"
  $SUDO mkdir -p "$STAGE"
  $SUDO unzip -q "$ZIP" -d "$STAGE.zip"
  $SUDO cp -a "$STAGE.zip/doobit/." "$STAGE/"
  $SUDO rm -rf "$STAGE.zip"
  $SUDO chown -R root:"$SVC_USER" "$STAGE"
  $SUDO chmod -R g+rX,o-rwx "$STAGE"
  pass "unpacked to $STAGE"

  $SUDO "$APP_DIR/.venv/bin/pip" install -q -r "$STAGE/requirements.txt"
  pass "dependencies up to date in the existing virtualenv"

  why "Unit tests, run as the service user with the real virtualenv. This is where a bad crest or a parsing slip shows up."
  local out
  out="$(in_dir "$STAGE" "$APP_DIR/.venv/bin/python" -m unittest discover -s tests -t . 2>&1)" \
    || fail "unit tests failed. The live server was NOT touched." "paste me this output: ${out//$'\n'/ | }"
  pass "unit tests: $(tail -n 3 <<<"$out" | tr '\n' ' ')"

  local old="$BUNDLE/doobit-old-app/app.py" tmp
  if [[ "$SKIP_PARITY" == "1" || ! -f "$old" ]]; then
    warn "AFL parity check skipped (needs $old). The unit tests above still cover AFL."
    return 0
  fi
  why "Parity check: every AFL team pairing rendered by your OLD app and the NEW code must match pixel for pixel. Proves adding NBA did not change AFL."
  tmp="$(mktemp /tmp/old_app.XXXXXX.py)"
  cp "$old" "$tmp" && chmod 644 "$tmp"
  out="$(in_dir "$STAGE" "$APP_DIR/.venv/bin/python" tools/parity_check.py "$tmp" 2>&1)" || true
  rm -f "$tmp"
  grep -q "PARITY OK" <<<"$out" \
    || fail "AFL parity check failed. The live server was NOT touched. Output: ${out//$'\n'/ | }" \
            "paste me this output"
  pass "$(grep 'rendering identical' <<<"$out")"
}

# =============================================================================
phase_swap() {
  phase "3/5  Swap in the new code"
  why "Keeps a backup of the working version first, so one command can undo everything."

  $SUDO test -f "$STAGE/app.py" || fail "nothing staged" "run: ./deploy_nba.sh --only stage"

  $SUDO mkdir -p "$BACKUP_DIR"
  local backup="$BACKUP_DIR/doobit-code-$(date +%Y%m%d-%H%M%S).tgz"
  $SUDO tar -czf "$backup" --exclude='.venv' --exclude='__pycache__' \
    -C "$(dirname "$APP_DIR")" "$(basename "$APP_DIR")"
  $SUDO chmod 600 "$backup"
  pass "backup saved: $backup"
  # Keep the newest 3 backups.
  ls -1t "$BACKUP_DIR"/doobit-code-*.tgz | tail -n +4 | while read -r old; do $SUDO rm -f "$old"; done

  $SUDO cp -a "$STAGE/." "$APP_DIR/"
  $SUDO chown -R root:"$SVC_USER" "$APP_DIR"
  $SUDO chmod -R g+rX,o-rwx "$APP_DIR"
  $SUDO rm -rf "$STAGE"
  $SUDO test -f "$APP_DIR/providers/nba.py" || fail "NBA files are not in $APP_DIR after the copy"
  pass "new code in place (the running server still holds the old code until it restarts)"
}

# =============================================================================
phase_restart() {
  phase "4/5  Restart and check both sports"
  why "Only a restart makes gunicorn load the new code. If anything below fails, the old version is restored automatically."

  $SUDO systemctl restart doobit
  if ! wait_for_local; then
    warn "service did not come up with the new code; rolling back"
    do_rollback
    fail "the new version would not start (rolled back, AFL is serving again)" \
         "paste me: sudo journalctl -u doobit -n 60 --no-pager"
  fi
  pass "service restarted with the new code"

  why "The same black-box checks for each sport against the real server: frame shape, caching, ETag/304, errors, legacy route."
  local league
  for league in "${LEAGUES[@]}"; do
    if ! run_league_checks "http://127.0.0.1:$PORT" "$league"; then
      warn "$league checks failed; rolling back"
      do_rollback
      fail "$league checks failed on the new version (rolled back, AFL is serving again)" \
           "paste me the check output above"
    fi
  done

  local state
  state="$(curl -s -m 10 "http://127.0.0.1:$PORT/v1/nba/state" || true)"
  info "NBA is currently showing: $(python3 -c '
import json,sys
g=json.loads(sys.argv[1])
print("%s v %s (%s, %s-%s)" % (g["home"], g["away"], g["status"], g["home_score"], g["away_score"]))' "$state" 2>/dev/null || echo "$state")"
}

# =============================================================================
phase_verify() {
  phase "5/5  End-to-end checks"
  why "Same checks, but through Cloudflare, i.e. exactly what your boards will hit."

  local league
  for league in "${LEAGUES[@]}"; do
    run_league_checks "$PUBLIC_URL" "$league" \
      || fail "$league checks failed through Cloudflare" "paste me the output above"
  done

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

  printf '\n%sNBA is live.%s Remaining manual checks:\n' "$BOLD" "$OFF"
  info "1. Point your dev Doobit at  $PUBLIC_URL/v1/nba/frame  (firmware pixelsURL) and flash it."
  info "   Serial monitor should show 'Payload Received' then 'Not Modified'."
  info "2. Check your AFL boards still show their game."
  info "3. To undo everything:  ./deploy_nba.sh --rollback"
}

# =============================================================================
usage() { sed -n '2,26p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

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
  why "Puts the most recent backup of the code back and restarts the service."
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
