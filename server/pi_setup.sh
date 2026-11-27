#!/usr/bin/env bash
# =============================================================================
# pi_setup.sh - rebuild the Doobit server on a fresh Raspberry Pi OS Lite (64-bit).
#
# Run as your normal user (it uses sudo where needed), NOT as root, from a folder
# containing the files below. Every step prints WHY it exists, then PASS or FAIL.
# The first FAIL stops the script and says what to do next.
#
#   ~/doobit-refactor.zip      the code
#   ~/recovery/                your extracted recovery bundle:
#                                cloudflared-etc/   (config.yml + <tunnel-id>.json)
#                                doobit-old-app/    (the old app.py, for the parity check)
#
# Usage:
#   ./pi_setup.sh                 run every phase in order
#   ./pi_setup.sh --list          list the phases
#   ./pi_setup.sh --only deploy   run one phase (safe to re-run)
#   ./pi_setup.sh --from tunnel   run from a phase to the end (resume after a fix)
#
# Settings can be overridden with environment variables, e.g.  PORT=8001 ./pi_setup.sh
#   ZIP  BUNDLE  APP_DIR  PORT  PUBLIC_URL  TAILSCALE_ARGS  SKIP_PARITY=1
# =============================================================================
set -Eeuo pipefail

ZIP="${ZIP:-$HOME/doobit-refactor.zip}"
BUNDLE="${BUNDLE:-$HOME/recovery}"
APP_DIR="${APP_DIR:-/opt/doobit}"
PORT="${PORT:-8000}"
PUBLIC_URL="${PUBLIC_URL:-https://led.thedoobitproject.com}"
TAILSCALE_ARGS="${TAILSCALE_ARGS:-}"
SKIP_PARITY="${SKIP_PARITY:-0}"
SVC_USER="doobit"
PHASES=(base tailscale tunnel deploy service verify)

# --- tiny UI helpers ---------------------------------------------------------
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

# Run a command as the service user from inside the app directory.
# The cd must happen AS that user: the directory is closed to everyone else,
# so a cd in the calling (admin) shell is refused.
in_app() {
  as_user "$SVC_USER" env PYTHONDONTWRITEBYTECODE=1 \
    sh -c 'cd "$1" && shift && exec "$@"' _ "$APP_DIR" "$@"
}

# Run a command as another user, working from the current directory.
as_user() {
  local user="$1"; shift
  if [[ $EUID -eq 0 ]]; then runuser -u "$user" -- "$@"; else sudo -u "$user" "$@"; fi
}

http_code() { curl -s -o /dev/null -m 10 -w '%{http_code}' "$1" || true; }

# =============================================================================
phase_base() {
  phase "1/6  Base system"
  why "A patched OS plus every tool later steps need. A wrong clock breaks HTTPS and the tunnel."

  $SUDO apt-get update -qq
  $SUDO env DEBIAN_FRONTEND=noninteractive apt-get -y -qq full-upgrade
  $SUDO env DEBIAN_FRONTEND=noninteractive apt-get -y -qq install \
    unzip python3-venv git curl ca-certificates

  [[ "$(uname -m)" == "aarch64" ]] \
    || fail "expected a 64-bit OS (aarch64), got $(uname -m)" \
            "reflash with Raspberry Pi OS Lite (64-bit)"
  pass "64-bit OS"

  [[ "$(timedatectl show -p NTPSynchronized --value)" == "yes" ]] \
    || fail "clock is not synchronised yet" "wait a minute, then: ./pi_setup.sh --only base"
  pass "clock synchronised, timezone $(timedatectl show -p Timezone --value)"

  python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' \
    || fail "need Python 3.9 or newer, found $(python3 --version)"
  pass "$(python3 --version)"

  local pending
  pending="$(apt list --upgradable 2>/dev/null | tail -n +2 | wc -l)"
  if [[ "$pending" -gt 0 ]]; then
    warn "$pending package(s) still upgradable (often held back). A reboot at the end is wise."
  else
    pass "system fully up to date"
  fi
}

# =============================================================================
phase_tailscale() {
  phase "2/6  Tailscale"
  why "A stable private address for SSH that does not depend on your router or LAN."
  info "Before this: delete the OLD Pi in the Tailscale admin console, or this one gets a '-1' name."

  if ! command -v tailscale >/dev/null 2>&1; then
    curl -fsSL https://tailscale.com/install.sh | $SUDO sh
  fi
  if ! tailscale ip -4 >/dev/null 2>&1; then
    info "Open the URL below on any device and approve this machine."
    # shellcheck disable=SC2086  # TAILSCALE_ARGS is meant to word-split
    $SUDO tailscale up $TAILSCALE_ARGS
  fi
  tailscale ip -4 >/dev/null 2>&1 || fail "Tailscale has no address" "run: sudo tailscale up"
  pass "tailnet address $(tailscale ip -4 | head -1)"
  info "Check the name in 'tailscale status' matches your old one (no '-1' suffix)."
}

# =============================================================================
phase_tunnel() {
  phase "3/6  Cloudflare tunnel"
  why "Reconnects your EXISTING tunnel (same ID), so DNS and Access policy need no changes."
  info "Only the 'cloudflared' user may read the tunnel secret (least privilege)."

  local src="$BUNDLE/cloudflared-etc" creds tunnel_id
  [[ -f "$src/config.yml" ]] \
    || fail "missing $src/config.yml" "extract your bundle first: tar -xzf pi-recovery-*.tar.gz -C ~"

  creds="$(grep -E '^credentials-file:' "$src/config.yml" | awk '{print $2}' || true)"
  tunnel_id="$(grep -E '^tunnel:' "$src/config.yml" | awk '{print $2}' || true)"
  [[ -n "$creds" && -n "$tunnel_id" ]] \
    || fail "config.yml has no 'tunnel:' or 'credentials-file:' line"
  [[ -f "$src/$(basename "$creds")" ]] \
    || fail "missing credentials file $(basename "$creds") in $src" \
            "copy your saved <tunnel-id>.json into $src"
  [[ "$(basename "$creds" .json)" == "$tunnel_id" ]] \
    || fail "tunnel ID in config.yml does not match the credentials filename"
  pass "bundle has config.yml and matching credentials for tunnel $tunnel_id"

  if ! command -v cloudflared >/dev/null 2>&1; then
    curl -fsSL -o /tmp/cloudflared.deb \
      https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-arm64.deb
    $SUDO apt-get install -y -qq /tmp/cloudflared.deb
  fi
  pass "cloudflared installed ($(cloudflared --version | head -1))"

  id cloudflared >/dev/null 2>&1 \
    || $SUDO useradd --system --no-create-home --shell /usr/sbin/nologin cloudflared
  $SUDO mkdir -p /etc/cloudflared
  $SUDO cp -a "$src/." /etc/cloudflared/
  $SUDO chown -R cloudflared: /etc/cloudflared
  $SUDO chmod 600 "/etc/cloudflared/$(basename "$creds")"
  as_user cloudflared test -r "/etc/cloudflared/$(basename "$creds")" \
    || fail "the cloudflared user cannot read its credentials"
  pass "credentials in place, readable only by the cloudflared user"

  # Same unit and drop-in your old Pi used.
  $SUDO tee /etc/systemd/system/cloudflared.service >/dev/null <<'EOF'
[Unit]
Description=Cloudflare Tunnel client
After=network-online.target
Wants=network-online.target

[Service]
TimeoutStartSec=15
Type=notify
ExecStart=/usr/bin/cloudflared --no-autoupdate --config /etc/cloudflared/config.yml tunnel run
Restart=on-failure
RestartSec=5s

[Install]
WantedBy=multi-user.target
EOF
  $SUDO mkdir -p /etc/systemd/system/cloudflared.service.d
  printf '[Service]\nUser=cloudflared\n' \
    | $SUDO tee /etc/systemd/system/cloudflared.service.d/override.conf >/dev/null
  $SUDO systemctl daemon-reload
  $SUDO systemctl enable cloudflared >/dev/null 2>&1
  $SUDO systemctl restart cloudflared

  local i
  for i in $(seq 1 15); do
    if $SUDO journalctl -u cloudflared --no-pager -n 60 2>/dev/null | grep -qi "registered tunnel connection"; then
      pass "tunnel connected to Cloudflare"
      break
    fi
    sleep 2
    [[ "$i" -lt 15 ]] || fail "tunnel did not register within 30s" \
      "paste me: sudo journalctl -u cloudflared -n 40 --no-pager"
  done

  local code
  code="$(http_code "$PUBLIC_URL/v1/afl/frame")"
  case "$code" in
    502) pass "public URL reaches the Pi (502 = tunnel works, app not deployed yet: expected now)" ;;
    200|304) pass "public URL answers $code (app already running)" ;;
    530) fail "Cloudflare says the tunnel is not connected (error 1033)" "check the journal for cloudflared" ;;
    404) fail "got 404: hostname does not match the ingress rule in config.yml" ;;
    *)   fail "unexpected HTTP status '$code' from $PUBLIC_URL" ;;
  esac
}

# =============================================================================
phase_deploy() {
  phase "4/6  Deploy the Doobit code"
  why "Runs as an unprivileged 'doobit' user; code is owned by root so the service can read it but never modify it."

  [[ -f "$ZIP" ]] || fail "missing $ZIP" "scp doobit-refactor.zip to this Pi"

  id "$SVC_USER" >/dev/null 2>&1 \
    || $SUDO useradd --system --home-dir "$APP_DIR" --no-create-home --shell /usr/sbin/nologin "$SVC_USER"

  local stage
  stage="$(mktemp -d)"
  unzip -q "$ZIP" -d "$stage"
  [[ -f "$stage/doobit/app.py" ]] || fail "zip does not contain doobit/app.py"
  $SUDO mkdir -p "$APP_DIR"
  $SUDO cp -a "$stage/doobit/." "$APP_DIR/"
  rm -rf "$stage"
  pass "code copied to $APP_DIR"

  $SUDO test -x "$APP_DIR/.venv/bin/python" || $SUDO python3 -m venv "$APP_DIR/.venv"   # test as root: the folder is closed to your own user
  $SUDO "$APP_DIR/.venv/bin/pip" install -q -r "$APP_DIR/requirements.txt"
  $SUDO chown -R root:"$SVC_USER" "$APP_DIR"
  $SUDO chmod -R g+rX,o-rwx "$APP_DIR"
  pass "dependencies installed in a private virtualenv; permissions locked down"

  why "Unit tests prove the logic works on THIS Pi, run as the service user so permissions are proven too."
  local out
  out="$(in_app .venv/bin/python -m unittest discover -s tests -t . 2>&1)" \
    || fail "unit tests failed" "paste me this output: ${out//$'\n'/ | }"
  pass "unit tests: $(tail -n 3 <<<"$out" | tr '\n' ' ')"

  if [[ "$SKIP_PARITY" == "1" ]]; then
    warn "parity check skipped (SKIP_PARITY=1)"
    return
  fi
  why "Parity check renders every team pairing through your OLD app and the NEW code and compares all 64 pixels."
  local old="$BUNDLE/doobit-old-app/app.py" tmp
  [[ -f "$old" ]] || fail "missing $old" "extract your bundle, or re-run with SKIP_PARITY=1 (not recommended)"
  tmp="$(mktemp /tmp/old_app.XXXXXX.py)"
  cp "$old" "$tmp" && chmod 644 "$tmp"
  out="$(in_app .venv/bin/python tools/parity_check.py "$tmp" 2>&1)" || true
  rm -f "$tmp"
  grep -q "PARITY OK" <<<"$out" \
    || fail "parity check did not pass. Output: ${out//$'\n'/ | }" \
            "stop here and send me this output plus the old app.py - your live app differs from the one I refactored"
  pass "$(grep 'rendering identical' <<<"$out")"
}

# =============================================================================
phase_service() {
  phase "5/6  Run it as a service"
  why "Starts at boot and restarts itself after a crash, with nobody touching the Pi."

  # Gunicorn 25+ opens a control socket in the user's home. Our service user has no writable home
  # (on purpose), so switch it off where the flag exists.
  local ctl="" help_text
  help_text="$($SUDO "$APP_DIR/.venv/bin/gunicorn" --help 2>/dev/null || true)"   # capture first: a pipe + pipefail can misreport
  if grep -q -- '--no-control-socket' <<<"$help_text"; then
    ctl="--no-control-socket"
  fi

  $SUDO tee /etc/systemd/system/doobit.service >/dev/null <<EOF
[Unit]
Description=Doobit server (gunicorn)
After=network-online.target
Wants=network-online.target

[Service]
User=$SVC_USER
Group=$SVC_USER
WorkingDirectory=$APP_DIR
Environment=PYTHONDONTWRITEBYTECODE=1
# One worker + threads = one shared cache, so one Squiggle fetch serves every device.
ExecStart=$APP_DIR/.venv/bin/gunicorn -w 1 --threads 4 $ctl -b 127.0.0.1:$PORT app:app
Restart=always
RestartSec=3
# Hardening: the app only reads its own code and talks to the network.
# If the service will not start, comment these four out first to see whether they are the cause.
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
  $SUDO systemctl daemon-reload
  $SUDO systemctl enable doobit >/dev/null 2>&1
  $SUDO systemctl restart doobit
  wait_for_local || fail "service did not answer on port $PORT" \
    "paste me: sudo journalctl -u doobit -n 40 --no-pager"
  pass "service is up on 127.0.0.1:$PORT"

  why "Black-box checks of the real server: frame shape, caching, ETag/304, errors, legacy route."
  run_checks "http://127.0.0.1:$PORT"

  why "Kill it on purpose: Restart=always should bring it back without you."
  $SUDO systemctl kill --signal=SIGKILL doobit
  sleep 6
  wait_for_local || fail "service did not come back after being killed" \
    "paste me: sudo journalctl -u doobit -n 40 --no-pager"
  pass "systemd restarted it after SIGKILL"
}

wait_for_local() {
  local i
  for i in $(seq 1 15); do
    if [[ "$(http_code "http://127.0.0.1:$PORT/v1/leagues")" == "200" ]]; then return 0; fi
    sleep 2
  done
  return 1
}

run_checks() {
  local out
  out="$(in_app .venv/bin/python tools/check_endpoint.py "$1" 2>&1)" || true
  if grep -q "14/14 checks passed" <<<"$out"; then
    pass "14/14 endpoint checks against $1"
  else
    printf '%s\n' "$out" | sed 's/^/         /'
    fail "endpoint checks failed against $1" "paste me the output above"
  fi
}

# =============================================================================
phase_verify() {
  phase "6/6  End-to-end checks"
  why "Same checks, but through Cloudflare, i.e. exactly what your boards will hit."

  run_checks "$PUBLIC_URL"

  why "'enabled' means it starts by itself after a power cut."
  local unit
  for unit in doobit cloudflared tailscaled; do
    [[ "$($SUDO systemctl is-enabled "$unit" 2>/dev/null)" == "enabled" ]] \
      || fail "$unit is not enabled at boot" "run: sudo systemctl enable $unit"
    [[ "$($SUDO systemctl is-active "$unit" 2>/dev/null)" == "active" ]] \
      || fail "$unit is not running" "paste me: sudo journalctl -u $unit -n 40 --no-pager"
  done
  pass "doobit, cloudflared and tailscaled are enabled and running"

  printf '\n%sAll automated checks passed.%s Remaining manual checks:\n' "$BOLD" "$OFF"
  info "1. sudo reboot, wait ~90s, reconnect, then: ./pi_setup.sh --only verify"
  info "2. On your laptop: py tools\\check_endpoint.py $PUBLIC_URL   (14/14)"
  info "3. Dev Doobit: serial monitor shows 'Payload Received' then 'Not Modified'."
}

# =============================================================================
usage() { sed -n '2,24p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

only=""; from=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --only) only="${2:-}"; shift 2 ;;
    --from) from="${2:-}"; shift 2 ;;
    --list) printf '%s\n' "${PHASES[@]}"; exit 0 ;;
    -h|--help) usage; exit 0 ;;
    *) printf 'unknown option: %s\n' "$1" >&2; usage; exit 2 ;;
  esac
done

valid() { local p; for p in "${PHASES[@]}"; do [[ "$p" == "$1" ]] && return 0; done; return 1; }
if [[ -n "$only" ]] && ! valid "$only"; then printf 'unknown phase: %s\n' "$only" >&2; exit 2; fi
if [[ -n "$from" ]] && ! valid "$from"; then printf 'unknown phase: %s\n' "$from" >&2; exit 2; fi

if [[ $EUID -ne 0 ]]; then sudo -v || fail "sudo is required"; fi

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
