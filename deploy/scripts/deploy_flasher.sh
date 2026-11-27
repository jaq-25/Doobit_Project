#!/usr/bin/env bash
# =============================================================================
# deploy_flasher.sh - put the Doobit firmware-installer website on the Pi.
#
# Run as your normal user (it uses sudo where needed), NOT as root, on the Pi that
# pi_setup.sh built. Every step prints WHY it exists, then PASS or FAIL. The first FAIL
# stops the script and says what to do next.
#
# The site is a second, separate service next to the score server:
#   doobit           127.0.0.1:8000   the score API your boards poll        (NOT touched)
#   doobit-flasher   127.0.0.1:8001   this website (its own user, own folder)
# so a mistake here cannot take the boards' score feed down. If the new site misbehaves right
# after it is switched on, the previous version is put back automatically (or, on a first
# install, the new service is switched off again).
#
#   ~/doobit-flasher.zip       the site (folder doobit-flasher/), with its firmware in firmware/
#
# Usage:
#   ./deploy_flasher.sh                 run every phase in order
#   ./deploy_flasher.sh --list          list the phases
#   ./deploy_flasher.sh --only stage    run one phase (safe to re-run)
#   ./deploy_flasher.sh --from tunnel   run from a phase to the end (resume after a fix)
#   ./deploy_flasher.sh --rollback      put the previous version back by hand
#
# Settings can be overridden with environment variables, e.g.  PORT=8002 ./deploy_flasher.sh
#   ZIP  APP_DIR  PORT  SITE_HOST  PUBLIC_URL  BACKUP_DIR  API_PORT  WORKERS
#   SKIP_TUNNEL=1   (do not touch the Cloudflare tunnel config)
# =============================================================================
set -Eeuo pipefail

ZIP="${ZIP:-$HOME/doobit-flasher.zip}"
APP_DIR="${APP_DIR:-/opt/doobit-flasher}"
PORT="${PORT:-8001}"
API_PORT="${API_PORT:-8000}"
WORKERS="${WORKERS:-2}"
SITE_HOST="${SITE_HOST:-flash.thedoobitproject.com}"
PUBLIC_URL="${PUBLIC_URL:-https://$SITE_HOST}"
API_PUBLIC_URL="${API_PUBLIC_URL:-https://led.thedoobitproject.com}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/doobit-flasher}"
STAGE="${STAGE:-/var/tmp/doobit-flasher-stage}"
UNIT_DIR="${UNIT_DIR:-/etc/systemd/system}"
CF_CONFIG="${CF_CONFIG:-/etc/cloudflared/config.yml}"
SKIP_TUNNEL="${SKIP_TUNNEL:-0}"
SVC_USER="doobit-flasher"
UNIT="doobit-flasher"
PHASES=(preflight stage swap restart tunnel verify)

# --- tiny UI helpers (same as pi_setup.sh / deploy_nba.sh) --------------------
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
TMP_WORK=""
trap '[[ -z "$TMP_WORK" ]] || rm -rf "$TMP_WORK"' EXIT
trap 'printf "   %sFAIL%s  unexpected error on line %s (command: %s)\n" "$RED" "$OFF" "$LINENO" "$BASH_COMMAND" >&2' ERR

if [[ $EUID -eq 0 ]]; then SUDO=""; else SUDO="sudo"; fi

# Run a command as another user, working from the current directory.
as_user() {
  local user="$1"; shift
  if [[ $EUID -eq 0 ]]; then runuser -u "$user" -- "$@"; else sudo -u "$user" "$@"; fi
}

# Run a command as the service user from inside a directory. The cd must happen AS that user:
# the app and staging folders are closed to everyone else, so a cd in your own shell is refused.
in_dir() {
  local dir="$1"; shift
  as_user "$SVC_USER" env PYTHONDONTWRITEBYTECODE=1 \
    sh -c 'cd "$1" && shift && exec "$@"' _ "$dir" "$@"
}

http_code() { curl -s -o /dev/null -m 10 -w '%{http_code}' "$1" || true; }

wait_for_local() {
  local i
  for i in $(seq 1 15); do
    if [[ "$(http_code "http://127.0.0.1:$PORT/healthz")" == "200" ]]; then return 0; fi
    sleep 2
  done
  return 1
}

# Black-box checks of a RUNNING site. $1 = base URL. Prints the report only if something failed.
run_checks() {
  local out
  if out="$(in_dir "$APP_DIR" "$APP_DIR/.venv/bin/python" -I tools/check_site.py "$1" 2>&1)"; then
    pass "$(tail -n 1 <<<"$out") against $1"
    grep 'WARN' <<<"$out" | while read -r line; do warn "${line#WARN  }"; done || true
    return 0
  fi
  printf '%s\n' "$out" | sed 's/^/         /'
  return 1
}

latest_backup() { ls -1t "$BACKUP_DIR"/flasher-code-*.tgz 2>/dev/null | head -1 || true; }

# Empty the app folder except the virtualenv, so files removed in a new release really go away.
wipe_app_code() {
  $SUDO find "$APP_DIR" -mindepth 1 -maxdepth 1 ! -name .venv -exec rm -rf {} +
}

lock_down() {
  $SUDO chown -R root:"$SVC_USER" "$APP_DIR"
  $SUDO chmod -R g+rX,o-rwx "$APP_DIR"
}

# Undo a failed switch-over. $1 = backup file, or "none" for a first install (nothing to go back to).
do_rollback() {
  local backup="${1:-$(latest_backup)}"
  if [[ "$backup" == "none" ]]; then
    $SUDO systemctl stop "$UNIT" || true
    $SUDO systemctl disable "$UNIT" >/dev/null 2>&1 || true
    info "first install: the new service is switched off again (the score server was never touched)"
    return 0
  fi
  if [[ -z "$backup" ]] || ! $SUDO test -f "$backup"; then
    fail "no backup found in $BACKUP_DIR" "nothing to roll back to"
  fi
  info "restoring $backup"
  wipe_app_code
  $SUDO tar -xzf "$backup" -C "$(dirname "$APP_DIR")"
  lock_down
  $SUDO systemctl restart "$UNIT"
  wait_for_local || fail "the site did not answer after the rollback" \
    "paste me: sudo journalctl -u $UNIT -n 40 --no-pager"
  pass "previous version is running again"
}

# =============================================================================
phase_preflight() {
  phase "1/6  Is it safe to start?"
  why "Confirms the score server your boards depend on is healthy BEFORE we change anything, so any later problem is ours."

  [[ "$(http_code "http://127.0.0.1:$API_PORT/v1/leagues")" == "200" ]] \
    || fail "the score server does not answer on port $API_PORT" \
            "this script does not touch it, but fix it first: sudo journalctl -u doobit -n 40 --no-pager"
  pass "score server answering on 127.0.0.1:$API_PORT (it stays untouched)"

  [[ -f "$ZIP" ]] || fail "missing $ZIP" "copy doobit-flasher.zip to this Pi first (see the instructions)"
  local listing
  listing="$(unzip -l "$ZIP")"
  local need
  for need in doobit-flasher/app.py doobit-flasher/catalog.py doobit-flasher/firmware/catalog.json \
              doobit-flasher/static/vendor/esp-web-tools/install-button.js doobit-flasher/tools/check_site.py; do
    grep -q " $need\$" <<<"$listing" || fail "$ZIP does not contain $need" "you probably copied an incomplete zip; send the newest one"
  done
  grep -qE " doobit-flasher/firmware/[^/]+\.bin\$" <<<"$listing" \
    || fail "$ZIP contains no firmware (.bin) to offer" \
            "publish one first: python tools/manage_firmware.py add <file>.merged.bin --id v2 ... (see README)"
  pass "zip has the site, the vendored flasher and at least one firmware"

  local free_mb
  free_mb="$(df -Pm "$(dirname "$APP_DIR")" | awk 'NR==2 {print $4}')"
  [[ "$free_mb" -ge 200 ]] || fail "only ${free_mb} MB free" "free some space first (sudo apt-get clean)"
  pass "${free_mb} MB free"

  python3 -c 'import venv, ensurepip' 2>/dev/null \
    || fail "python3-venv is missing" "sudo apt-get install -y python3-venv"
  pass "$(python3 --version) with venv"

  why "Port $PORT must be free, or already ours (a re-deploy)."
  if command -v ss >/dev/null 2>&1 && [[ -n "$(ss -ltnH "sport = :$PORT" 2>/dev/null)" ]]; then
    [[ "$($SUDO systemctl is-active "$UNIT" 2>/dev/null || true)" == "active" ]] \
      || fail "something other than $UNIT is already listening on port $PORT" \
              "choose another port:  PORT=8002 ./deploy_flasher.sh   (see: ss -ltnp)"
    pass "port $PORT is held by the current $UNIT (this is an update)"
  else
    pass "port $PORT is free"
  fi
}

# =============================================================================
phase_stage() {
  phase "2/6  Test the new site on the side"
  why "The new code is unpacked and tested in a scratch folder. The live site keeps running the old code meanwhile, so a failure here costs nothing."

  id "$SVC_USER" >/dev/null 2>&1 \
    || $SUDO useradd --system --home-dir "$APP_DIR" --no-create-home --shell /usr/sbin/nologin "$SVC_USER"
  pass "service user '$SVC_USER' exists (no login, no shell, owns nothing)"

  $SUDO mkdir -p "$APP_DIR"
  $SUDO chown root:"$SVC_USER" "$APP_DIR"
  $SUDO chmod 750 "$APP_DIR"
  $SUDO test -x "$APP_DIR/.venv/bin/python" || $SUDO python3 -m venv "$APP_DIR/.venv"   # test as root: the folder is closed to your own user

  $SUDO rm -rf "$STAGE" "$STAGE.zip"
  $SUDO mkdir -p "$STAGE"
  $SUDO unzip -q "$ZIP" -d "$STAGE.zip"
  $SUDO test -f "$STAGE.zip/doobit-flasher/app.py" || fail "zip does not contain doobit-flasher/app.py"
  $SUDO cp -a "$STAGE.zip/doobit-flasher/." "$STAGE/"
  $SUDO rm -rf "$STAGE.zip"
  $SUDO chown -R root:"$SVC_USER" "$STAGE"
  $SUDO chmod -R g+rX,o-rwx "$STAGE"
  pass "unpacked to $STAGE"

  $SUDO "$APP_DIR/.venv/bin/pip" install -q -r "$STAGE/requirements.txt"
  lock_down
  pass "dependencies installed in a private virtualenv ($($SUDO "$APP_DIR/.venv/bin/python" -c 'import flask; print("Flask", flask.__version__)' 2>/dev/null || echo Flask))"

  why "Every firmware in the zip is re-checked byte for byte: the right chip, a complete merged image, and the SHA-256 recorded when it was published. A wrong or damaged file would leave someone's Doobit unable to boot."
  local out
  out="$(in_dir "$STAGE" "$APP_DIR/.venv/bin/python" -I tools/manage_firmware.py --firmware-dir "$STAGE/firmware" check 2>&1)" \
    || fail "the firmware catalogue is not healthy. The live site was NOT touched. ${out//$'\n'/ | }" \
            "fix it where you build the zip: python tools/manage_firmware.py check"
  pass "$out"

  why "Unit tests, run as the service user with the real virtualenv, so permissions are proven too."
  out="$(in_dir "$STAGE" "$APP_DIR/.venv/bin/python" -m unittest discover -s tests -t . 2>&1)" \
    || fail "unit tests failed. The live site was NOT touched." "paste me this output: ${out//$'\n'/ | }"
  pass "unit tests: $(tail -n 3 <<<"$out" | tr '\n' ' ')"
}

# =============================================================================
phase_swap() {
  phase "3/6  Swap in the new site"
  why "Keeps a backup of the working version first, so one command can undo everything."

  $SUDO test -f "$STAGE/app.py" || fail "nothing staged" "run: ./deploy_flasher.sh --only stage"

  $SUDO mkdir -p "$BACKUP_DIR"
  local marker="$BACKUP_DIR/.last-swap" backup="none"
  if $SUDO test -f "$APP_DIR/app.py"; then
    backup="$BACKUP_DIR/flasher-code-$(date +%Y%m%d-%H%M%S).tgz"
    $SUDO tar -czf "$backup" --exclude='.venv' --exclude='__pycache__' \
      -C "$(dirname "$APP_DIR")" "$(basename "$APP_DIR")"
    $SUDO chmod 600 "$backup"
    pass "backup saved: $backup"
    # Keep the newest 3 backups.
    ls -1t "$BACKUP_DIR"/flasher-code-*.tgz | tail -n +4 | while read -r old; do $SUDO rm -f "$old"; done
  else
    pass "first install: nothing to back up"
  fi
  printf '%s\n' "$backup" | $SUDO tee "$marker" >/dev/null

  wipe_app_code
  $SUDO cp -a "$STAGE/." "$APP_DIR/"
  lock_down
  $SUDO rm -rf "$STAGE"
  $SUDO test -f "$APP_DIR/app.py" || fail "app.py is not in $APP_DIR after the copy"
  pass "new code in place (a running site still holds the old code until it restarts)"
}

# =============================================================================
phase_restart() {
  phase "4/6  Start it and check it"
  why "Runs the site as a service that starts at boot and restarts itself after a crash. If anything below fails, the previous state is restored automatically."

  # Gunicorn 25+ opens a control socket in the user's home. Our service user has no writable home
  # (on purpose), so switch it off where the flag exists.
  local ctl="" help_text
  help_text="$($SUDO "$APP_DIR/.venv/bin/gunicorn" --help 2>/dev/null || true)"   # capture first: a pipe + pipefail can misreport
  if grep -q -- '--no-control-socket' <<<"$help_text"; then ctl="--no-control-socket"; fi

  $SUDO tee "$UNIT_DIR/$UNIT.service" >/dev/null <<EOF
[Unit]
Description=Doobit firmware installer website (gunicorn)
After=network-online.target
Wants=network-online.target

[Service]
User=$SVC_USER
Group=$SVC_USER
WorkingDirectory=$APP_DIR
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=$APP_DIR/.venv/bin/gunicorn -w $WORKERS --threads 4 $ctl -b 127.0.0.1:$PORT app:app
Restart=always
RestartSec=3
# Hardening: the site only reads its own folder. If it will not start, comment these out first
# to see whether they are the cause.
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
PrivateDevices=true
CapabilityBoundingSet=
MemoryMax=300M

[Install]
WantedBy=multi-user.target
EOF
  $SUDO systemctl daemon-reload
  $SUDO systemctl enable "$UNIT" >/dev/null 2>&1
  $SUDO systemctl restart "$UNIT"

  local backup="none"
  if $SUDO test -f "$BACKUP_DIR/.last-swap"; then backup="$($SUDO cat "$BACKUP_DIR/.last-swap")"; fi

  if ! wait_for_local; then
    warn "the site did not come up healthy; rolling back"
    do_rollback "$backup"
    fail "the new site would not start (rolled back)" "paste me: sudo journalctl -u $UNIT -n 60 --no-pager"
  fi
  pass "$UNIT is up on 127.0.0.1:$PORT"

  why "Black-box checks of the real running site: the page, every manifest, every firmware downloaded and hashed, the flasher's parts, and attempts to read files it should never serve."
  if ! run_checks "http://127.0.0.1:$PORT"; then
    warn "checks failed; rolling back"
    do_rollback "$backup"
    fail "the checks failed on the new site (rolled back)" "paste me the check output above"
  fi

  why "Proof the score server your boards use was not disturbed by any of this."
  [[ "$(http_code "http://127.0.0.1:$API_PORT/v1/leagues")" == "200" ]] \
    || fail "the score server stopped answering on port $API_PORT" "paste me: sudo journalctl -u doobit -n 40 --no-pager"
  pass "score server still answering"
}

# =============================================================================
phase_tunnel() {
  phase "5/6  Make it reachable at https://$SITE_HOST"
  why "Your Cloudflare tunnel only forwards hostnames it has a rule for. This adds one rule for the new site and leaves every existing rule alone."

  if [[ "$SKIP_TUNNEL" == "1" ]]; then
    warn "tunnel step skipped (SKIP_TUNNEL=1)"
    return 0
  fi
  local snippet
  snippet="  - hostname: $SITE_HOST
    service: http://127.0.0.1:$PORT"
  if ! $SUDO test -f "$CF_CONFIG"; then
    warn "no $CF_CONFIG: this tunnel may be managed in the Cloudflare dashboard instead"
    info "In Zero Trust > Networks > Tunnels > your tunnel > Public hostname, add:"
    info "  hostname $SITE_HOST   service HTTP   URL 127.0.0.1:$PORT"
    return 0
  fi

  local tunnel_id work
  tunnel_id="$($SUDO grep -E '^tunnel:' "$CF_CONFIG" | awk '{print $2}' || true)"
  work="$(mktemp -d)"
  TMP_WORK="$work"   # removed by the EXIT trap below
  $SUDO cat "$CF_CONFIG" > "$work/config.yml"

  local rc=0
  $SUDO "$APP_DIR/.venv/bin/python" -I "$APP_DIR/tools/ingress_add.py" "$work/config.yml" "$SITE_HOST" \
    "http://127.0.0.1:$PORT" --out "$work/new.yml" >"$work/log" 2>&1 || rc=$?
  case "$rc" in
    3) pass "$SITE_HOST already has a rule in $CF_CONFIG" ;;
    2) warn "could not edit $CF_CONFIG safely: $(cat "$work/log")"
       info "Add this above the final '- service: http_status:404' line, then: sudo systemctl restart cloudflared"
       printf '%s\n' "$snippet" | sed 's/^/         /'
       return 0 ;;
    0) why "Cloudflare's own validator must accept the edited file before it replaces the live one."
       if ! cloudflared tunnel --config "$work/new.yml" ingress validate >"$work/validate" 2>&1 \
          && ! cloudflared --config "$work/new.yml" tunnel ingress validate >"$work/validate" 2>&1; then
         fail "cloudflared rejected the edited config: $(tr '\n' ' ' <"$work/validate")" \
              "nothing was changed. Add the rule by hand: $(tr '\n' ' ' <<<"$snippet")"
       fi
       pass "edited config is valid"
       local ts since
       ts="$(date +%Y%m%d-%H%M%S)"
       $SUDO cp -a "$CF_CONFIG" "$CF_CONFIG.bak-$ts"
       $SUDO cp "$work/new.yml" "$CF_CONFIG"
       $SUDO chown --reference="$CF_CONFIG.bak-$ts" "$CF_CONFIG"
       $SUDO chmod --reference="$CF_CONFIG.bak-$ts" "$CF_CONFIG"
       since="$(date '+%Y-%m-%d %H:%M:%S')"
       $SUDO systemctl restart cloudflared
       local i ok=0
       for i in $(seq 1 15); do
         if $SUDO journalctl -u cloudflared --no-pager --since "$since" 2>/dev/null | grep -qi "registered tunnel connection"; then ok=1; break; fi
         sleep 2
       done
       if [[ "$ok" -ne 1 ]]; then
         warn "tunnel did not reconnect with the new config; restoring the old one"
         $SUDO cp -a "$CF_CONFIG.bak-$ts" "$CF_CONFIG"
         $SUDO systemctl restart cloudflared
         fail "the tunnel would not reconnect with the new rule (old config restored)" \
              "paste me: sudo journalctl -u cloudflared -n 40 --no-pager"
       fi
       pass "tunnel reconnected with the new rule (old config kept as $CF_CONFIG.bak-$ts)" ;;
    *) fail "ingress_add failed unexpectedly: $(cat "$work/log")" ;;
  esac

  why "A tunnel rule is not enough: the hostname also needs a DNS record pointing at the tunnel."
  if getent hosts "$SITE_HOST" >/dev/null 2>&1; then
    pass "$SITE_HOST resolves in DNS"
  else
    warn "$SITE_HOST does not resolve yet. In the Cloudflare dashboard, DNS > Add record:"
    info "  Type CNAME   Name ${SITE_HOST%%.*}   Target ${tunnel_id:-<your-tunnel-id>}.cfargotunnel.com   Proxy ON (orange cloud)"
    info "then re-run:  ./deploy_flasher.sh --only verify"
  fi
}

# =============================================================================
phase_verify() {
  phase "6/6  End-to-end checks"
  why "Same checks as before, but through Cloudflare, i.e. exactly what your users will hit."

  run_checks "http://127.0.0.1:$PORT" || fail "local checks failed" "paste me the output above"

  local code
  code="$(http_code "$PUBLIC_URL/healthz")"
  case "$code" in
    200) run_checks "$PUBLIC_URL" || fail "checks failed through Cloudflare" \
           "paste me the output above. If the only complaint is the 'scripts only from this site' line, Cloudflare is injecting analytics: harmless (our CSP blocks it), but you can turn it off for this hostname" ;;
    000) warn "$PUBLIC_URL is not reachable yet (no DNS record?). The site itself is healthy; finish the DNS step above, then: ./deploy_flasher.sh --only verify" ;;
    *)   fail "$PUBLIC_URL/healthz answered HTTP $code" \
              "502/530 = the tunnel rule is missing or cloudflared is down; 404 = hostname not matched. Paste me: sudo journalctl -u cloudflared -n 40 --no-pager" ;;
  esac

  why "Boards fetch their scores from the API hostname. It must be exactly as healthy as before."
  [[ "$(http_code "$API_PUBLIC_URL/v1/leagues")" == "200" ]] \
    || fail "the score API through Cloudflare is not answering 200" "paste me: curl -si $API_PUBLIC_URL/v1/leagues | head -20"
  pass "score API still answers through Cloudflare"

  why "'enabled' means it starts by itself after a power cut."
  local u
  for u in "$UNIT" doobit cloudflared tailscaled; do
    [[ "$($SUDO systemctl is-enabled "$u" 2>/dev/null)" == "enabled" ]] \
      || fail "$u is not enabled at boot" "run: sudo systemctl enable $u"
    [[ "$($SUDO systemctl is-active "$u" 2>/dev/null)" == "active" ]] \
      || fail "$u is not running" "paste me: sudo journalctl -u $u -n 40 --no-pager"
  done
  pass "$UNIT, doobit, cloudflared and tailscaled are enabled and running"

  printf '\n%sThe installer is live.%s Remaining manual checks:\n' "$BOLD" "$OFF"
  info "1. On a computer with Chrome or Edge, open $PUBLIC_URL and install onto your dev Doobit."
  info "2. Plug in an already-flashed board and confirm the picker lists it and the install completes."
  info "3. Afterwards the board should show the blue Wi-Fi symbol, then (after setup) a game."
  info "4. To undo everything:  ./deploy_flasher.sh --rollback"
}

# =============================================================================
usage() { sed -n '2,/^set -Eeuo pipefail/{/^set -Eeuo/!p}' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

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
  why "Puts the most recent backup of the site back and restarts it. (The score server is not involved.)"
  do_rollback "$(latest_backup)"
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
