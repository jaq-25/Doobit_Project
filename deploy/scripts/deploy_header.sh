#!/usr/bin/env bash
# =============================================================================
# deploy_header.sh - the new 8x8 header icons, and "ACCOUNT" renamed to "DOOBITS",
# on the landing page, /app and the installer. Also: the header switches to LOGIN as
# soon as the server says your session has ended. Landing page text is kept.
#
# Run on the Pi as your normal user:
#   ./deploy_header.sh                 every phase in order
#   ./deploy_header.sh --only flasher  one phase (also: --from swap, --list)
#   ./deploy_header.sh --rollback      put both sites back
#
# ~/doobit-header-patch.zip: devices/home/{site-header.css,site-header.js,header.html}.
# Needs deploy_polish.sh first. No database, systemd or firmware changes.
# =============================================================================
set -Eeuo pipefail

ZIP="${ZIP:-$HOME/doobit-header-patch.zip}"
APP_DIR="${APP_DIR:-/opt/doobit}"
PORT="${PORT:-8000}"
PUBLIC_URL="${PUBLIC_URL:-https://led.thedoobitproject.com}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/doobit}"
STAGE="${STAGE:-/var/tmp/doobit-stage}"
SVC_USER="doobit"
FLASH_DIR="${FLASH_DIR:-/opt/doobit-flasher}"
FLASH_PORT="${FLASH_PORT:-8001}"
FLASH_BACKUPS="${FLASH_BACKUPS:-/var/backups/doobit-flasher}"
FSTAGE="${FSTAGE:-/var/tmp/doobit-flasher-header}"
PHASES=(preflight stage swap restart verify flasher)

phase() { printf '\n== %s ==\n' "$1"; }
why()   { printf '   WHY:  %s\n' "$1"; }
warn()  { printf '   WARN  %s\n' "$1"; }
info()  { printf '         %s\n' "$1"; }
pass()  { printf '   PASS  %s\n' "$1"; }
fail()  { printf '   FAIL  %s\n' "$1" >&2; [[ -z "${2:-}" ]] || printf '   NEXT: %s\n' "$2" >&2; exit 1; }
trap 'printf "   FAIL  unexpected error on line %s (%s)\n" "$LINENO" "$BASH_COMMAND" >&2' ERR

if [[ $EUID -eq 0 ]]; then SUDO=""; else SUDO="sudo"; fi
in_dir() {   # run a command as the service user from inside a folder
  local dir="$1"; shift
  local run=(sudo -u "$SVC_USER")
  [[ $EUID -ne 0 ]] || run=(runuser -u "$SVC_USER" --)
  "${run[@]}" env PYTHONDONTWRITEBYTECODE=1 sh -c 'cd "$1" && shift && exec "$@"' _ "$dir" "$@"
}
http_code() { curl -s -o /dev/null -m 10 -w '%{http_code}' "$1" || true; }
wait_for_local() {
  for _ in $(seq 1 15); do
    [[ "$(http_code "http://127.0.0.1:$PORT/v1/leagues")" == "200" ]] && return 0
    sleep 2
  done
  return 1
}
lock_down() { $SUDO chown -R root:"$SVC_USER" "$1"; $SUDO chmod -R g+rX,o-rwx "$1"; }
do_rollback() {
  local backup
  backup="$($SUDO sh -c 'ls -1t "$1"/doobit-code-*.tgz 2>/dev/null | head -1' _ "$BACKUP_DIR" || true)"
  [[ -n "$backup" ]] || fail "no backup found in $BACKUP_DIR"
  info "restoring $backup"
  $SUDO tar -xzf "$backup" -C "$(dirname "$APP_DIR")"
  lock_down "$APP_DIR"
  $SUDO systemctl restart doobit
  wait_for_local || fail "no answer after rollback" "paste me: sudo journalctl -u doobit -n 40 --no-pager"
  pass "previous code is running again"
}

# Edits pages in a scratch copy. $1 = app | flasher, $2 = folder
edit_site() {
  $SUDO python3 -I - "$@" <<'PY'
import glob, os, re, sys
kind, root = sys.argv[1], sys.argv[2]
say = lambda text: print("         " + text)

def head_add(path, lines):
    text = open(path).read()
    missing = [line for line in lines if line not in text]
    if missing:
        if "</head>" not in text:
            sys.exit(f"         no </head> in {path}")
        text = text.replace("</head>", "".join(f"  {line}\n" for line in missing) + "</head>", 1)
        open(path, "w").write(text)
    say(f"{os.path.relpath(path, root)}: {len(missing)} line(s) added to <head>")

css = lambda url: f'<link rel="stylesheet" href="{url}">'
js = lambda url, page: f'<script src="{url}" data-page="{page}" defer></script>'

if kind == "app":
    home = os.path.join(root, "devices/home/index.html")
    header = open(os.path.join(root, "devices/home/header.html")).read()
    text = open(home).read()
    new, n = re.subn(r"(<!-- header-start -->\n).*?([ \t]*<!-- header-end -->)",
                     lambda m: m[1] + header + m[2], text, count=1, flags=re.S)
    if not n:
        new, n = re.subn(r"""[ \t]*<header class="dbh">.*?</header>\n?""", lambda m: header, text, count=1, flags=re.S)
    if not n:
        sys.exit("         could not find the header in your landing page")
    new = re.sub(r"""[ \t]*<(?:link|script)\b[^>]*/home/header(?:-v3)?\.(?:css|js)[^>]*>(?:</script>)?\n?""", "", new)
    open(home, "w").write(new)
    say("landing page: header replaced, your text left alone")
    head_add(home, [css("/home/site-header.css"), js("/home/site-header.js", "landing")])
    app = os.path.join(root, "devices/web/index.html")
    page = open(app).read()
    page = re.sub(r"""[ \t]*<(?:link|script)\b[^>]*/home/header-v3\.(?:css|js)[^>]*>(?:</script>)?\n?""", "", page)
    open(app, "w").write(page)
    head_add(app, [css("/home/site-header.css"), js("/home/site-header.js", "app")])
else:
    base = os.path.join(root, "templates/base.html")
    text = open(base).read()
    text = re.sub(r"""[ \t]*<(?:link|script)\b[^>]*/static/(?:css|js)/dbh(?:-v3)?\.(?:css|js)[^>]*>(?:</script>)?\n?""", "", text)
    shared = os.path.join(root, ".dbh-header.html")
    header = open(shared).read()
    text = re.sub(r"(<!-- header-start -->\n).*?([ \t]*<!-- header-end -->)",
                  lambda m: m[1] + header + m[2], text, count=1, flags=re.S)
    os.remove(shared)
    open(base, "w").write(text)
    head_add(base, [css("/static/css/site-header.css"), js("/static/js/site-header.js", "flasher")])
    # The security policy must let this page ask the main site whether you are signed in.
    site = "https://led.thedoobitproject.com"
    for path in glob.glob(os.path.join(root, "*.py")):
        code = open(path).read()
        if "default-src" not in code or re.search(r"""connect-src [^;"]*""" + re.escape(site), code):
            continue
        if "connect-src" in code:
            new = re.sub(r"connect-src ", f"connect-src {site} ", code, count=1)
        else:
            def add(m):
                kept = "" if m[1].strip() == "'none'" else m[1].strip() + " "
                return f"{m[0]} connect-src {kept}{site};"
            new = re.sub(r"""default-src ([^;"]+);""", add, code, count=1)
        if new != code:
            open(path, "w").write(new)
            say(f"allowed the sign-in check in {os.path.basename(path)}")
        else:
            say(f"NOTE: could not update the security policy in {os.path.basename(path)}; send me that file")
PY
}

check_site() {   # $1 = base URL
  local base="$1" body path
  body="$(curl -s -m 15 "$base/" || true)"
  grep -q 'site-header.js' <<<"$body" || { info "$base/ does not load the new header"; return 1; }
  body="$(curl -s -m 15 "$base/app/" || true)"
  grep -q 'site-header.js' <<<"$body" || { info "$base/app/ does not load the new header"; return 1; }
  for path in home/site-header.css home/site-header.js v1/leagues; do
    [[ "$(http_code "$base/$path")" == "200" ]] || { info "$base/$path did not answer 200"; return 1; }
  done
  pass "landing page, /app/, the header files and /v1/leagues answer at $base"
}

phase_preflight() {
  phase "1/6  Is it safe to start?"
  why "Goal: change nothing unless the server is healthy and the last release is in place."
  [[ "$($SUDO systemctl is-active doobit 2>/dev/null)" == "active" ]] \
    || fail "the doobit service is not running" "paste me: sudo journalctl -u doobit -n 40 --no-pager"
  [[ "$(http_code "http://127.0.0.1:$PORT/v1/leagues")" == "200" ]] || fail "nothing answers on port $PORT"
  [[ -f "$ZIP" ]] || fail "missing $ZIP" "from your laptop, scp the zip to the Pi"
  local listing f
  listing="$(unzip -l "$ZIP")"
  for f in devices/home/{site-header.css,site-header.js,header.html}; do
    grep -q " doobit/$f\$" <<<"$listing" || fail "$ZIP lacks doobit/$f" "copy the newest zip again"
  done
  $SUDO grep -qE 'header-v3\.js|site-header\.js' "$APP_DIR/devices/home/index.html" 2>/dev/null \
    || fail "the previous release is not installed" "run ./deploy_polish.sh first"
  pass "server healthy, zip complete, previous release installed"
}

phase_stage() {
  phase "2/6  Test on the side"
  why "Goal: edit and test a scratch copy, so the live site is untouched if anything is wrong."
  local unpack="$STAGE.zip"
  $SUDO rm -rf "$STAGE" "$unpack"
  $SUDO mkdir -p "$STAGE"
  $SUDO tar -C "$APP_DIR" --exclude=.venv --exclude=__pycache__ -cf - . | $SUDO tar -C "$STAGE" -xf -
  $SUDO unzip -q "$ZIP" -d "$unpack"
  $SUDO cp -a "$unpack/doobit/." "$STAGE/"
  $SUDO rm -rf "$unpack"
  edit_site app "$STAGE"
  lock_down "$STAGE"
  local out
  out="$(in_dir "$STAGE" "$APP_DIR/.venv/bin/python" -m unittest discover -s tests -t . 2>&1)" \
    || { printf '%s\n' "$out"; fail "tests failed. The live server was NOT touched." "paste me the output above"; }
  pass "all tests: $(tail -n 3 <<<"$out" | tr '\n' ' ')"
}

phase_swap() {
  phase "3/6  Back up, then swap in"
  why "Goal: one command can always undo this."
  $SUDO test -f "$STAGE/app.py" || fail "nothing staged" "run: ./deploy_header.sh --only stage"
  local backup
  backup="$BACKUP_DIR/doobit-code-$(date +%Y%m%d-%H%M%S).tgz"
  $SUDO mkdir -p "$BACKUP_DIR"
  $SUDO tar -czf "$backup" --exclude=.venv --exclude=__pycache__ -C "$(dirname "$APP_DIR")" "$(basename "$APP_DIR")"
  $SUDO chmod 600 "$backup"
  $SUDO sh -c 'ls -1t "$1"/doobit-code-*.tgz | tail -n +4 | xargs -r rm -f' _ "$BACKUP_DIR"
  pass "backup: $backup"
  # Text you edited while the tests ran must not be lost: edit the live page again, now.
  $SUDO cp -a "$APP_DIR/devices/home/index.html" "$STAGE/devices/home/index.html"
  edit_site app "$STAGE" >/dev/null
  $SUDO cp -a "$STAGE/." "$APP_DIR/"
  lock_down "$APP_DIR"
  $SUDO rm -rf "$STAGE"
  pass "new files are in $APP_DIR"
}

phase_restart() {
  phase "4/6  Restart and check locally"
  why "Goal: gunicorn only loads new Python after a restart. A bad result is undone automatically."
  $SUDO systemctl restart doobit
  if ! wait_for_local || ! check_site "http://127.0.0.1:$PORT"; then
    info "rolling back"
    do_rollback
    fail "the new version failed its checks (rolled back)" "paste me: sudo journalctl -u doobit -n 60 --no-pager"
  fi
}

phase_verify() {
  phase "5/6  Check through Cloudflare"
  why "Goal: see what a visitor sees, and confirm the installer can ask whether you are signed in."
  check_site "$PUBLIC_URL" \
    || fail "public check failed (local passed)" "Cloudflare > Caching > Purge Everything, then ./deploy_header.sh --only verify"
  local reply
  reply="$(curl -sI -m 15 -H 'Origin: https://flash.thedoobitproject.com' "$PUBLIC_URL/api/me" || true)"
  if grep -qE '^HTTP/[0-9.]+ 401' <<<"$reply" && grep -qi '^access-control-allow-origin:' <<<"$reply"; then
    pass "signed-out check answers 401 and is readable by the installer"
  else
    warn "unexpected answer to the signed-in check. Send me:"
    printf '%s\n' "$reply" | head -12 | sed 's/^/         /'
  fi
}
as_flasher() {
  local dir="$1"; shift
  local run=(sudo -u doobit-flasher)
  [[ $EUID -ne 0 ]] || run=(runuser -u doobit-flasher --)
  "${run[@]}" env PYTHONDONTWRITEBYTECODE=1 sh -c 'cd "$1" && shift && exec "$@"' _ "$dir" "$@"
}
flasher_tests() { as_flasher "$FSTAGE" "$FLASH_DIR/.venv/bin/python" -m unittest discover -s tests -t . 2>&1; }
flasher_lock() { $SUDO chown -R root:doobit-flasher "$1"; $SUDO chmod -R g+rX,o-rwx "$1"; }
flasher_ok() {
  local base="http://127.0.0.1:$FLASH_PORT" page
  for _ in $(seq 1 10); do [[ "$(http_code "$base/healthz")" == "200" ]] && break; sleep 2; done
  page="$(curl -s -m 10 "$base/" || true)"
  grep -q 'site-header.js' <<<"$page" && [[ "$(http_code "$base/static/js/site-header.js")" == "200" ]] \
    && [[ "$(http_code "$base/static/css/site-header.css")" == "200" ]]
}
flasher_restore() {
  local backup
  backup="$($SUDO sh -c 'ls -1t "$1"/header-flasher-*.tgz 2>/dev/null | head -1' _ "$FLASH_BACKUPS" || true)"
  [[ -n "$backup" ]] || return 0
  $SUDO tar -xzf "$backup" -C "$(dirname "$FLASH_DIR")"
  flasher_lock "$FLASH_DIR"
  $SUDO systemctl restart doobit-flasher || true
  info "installer site restored from $backup"
}

phase_flasher() {
  phase "6/6  Same header on the installer site"
  why "Goal: identical header and sign-in behaviour. Problems here never touch the main site."
  if ! $SUDO test -f "$FLASH_DIR/templates/base.html"; then warn "no $FLASH_DIR/templates/base.html: skipped"; return 0; fi
  $SUDO rm -rf "$FSTAGE"; $SUDO mkdir -p "$FSTAGE"
  $SUDO tar -C "$FLASH_DIR" --exclude=.venv --exclude=__pycache__ -cf - . | $SUDO tar -C "$FSTAGE" -xf -
  flasher_lock "$FSTAGE"
  local baseline=0 out
  flasher_tests >/dev/null && baseline=1
  $SUDO mkdir -p "$FSTAGE/static/css" "$FSTAGE/static/js"
  { unzip -p "$ZIP" doobit/devices/home/site-header.css; printf '.home-link { color: inherit; text-decoration: none; }\n'; } \
    | $SUDO tee "$FSTAGE/static/css/site-header.css" >/dev/null
  unzip -p "$ZIP" doobit/devices/home/site-header.js | $SUDO tee "$FSTAGE/static/js/site-header.js" >/dev/null
  unzip -p "$ZIP" doobit/devices/home/header.html | sed 's#href="/#href="https://led.thedoobitproject.com/#g' \
    | $SUDO tee "$FSTAGE/.dbh-header.html" >/dev/null
  if ! edit_site flasher "$FSTAGE"; then warn "could not edit the template: installer left as it was"; return 0; fi
  flasher_lock "$FSTAGE"
  if [[ "$baseline" == "1" ]]; then
    if ! out="$(flasher_tests)"; then
      printf '%s\n' "$out"; warn "installer tests failed with the new header: left as it was. Paste me the output above."; return 0
    fi
    pass "installer tests pass with the new header"
  else
    info "installer tests do not run cleanly even unchanged, so relying on live checks"
  fi
  $SUDO mkdir -p "$FLASH_BACKUPS"
  local backup
  backup="$FLASH_BACKUPS/header-flasher-$(date +%Y%m%d-%H%M%S).tgz"
  $SUDO tar -czf "$backup" --exclude=.venv --exclude=__pycache__ -C "$(dirname "$FLASH_DIR")" "$(basename "$FLASH_DIR")"
  $SUDO chmod 600 "$backup"
  $SUDO cp -a "$FSTAGE/." "$FLASH_DIR/"
  flasher_lock "$FLASH_DIR"
  $SUDO rm -rf "$FSTAGE"
  $SUDO systemctl restart doobit-flasher || true
  if flasher_ok; then
    pass "installer is running with the new header (backup: $backup)"
  else
    warn "installer failed its check: putting it back"
    flasher_restore
  fi
}
only=""; from=""; rollback=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --only) only="${2:?phase name}"; shift 2 ;;
    --from) from="${2:?phase name}"; shift 2 ;;
    --rollback) rollback=1; shift ;;
    --list) printf '%s\n' "${PHASES[@]}"; exit 0 ;;
    *) printf 'usage: %s [--only PHASE | --from PHASE | --rollback | --list]\n' "$0"; exit 2 ;;
  esac
done
for p in $only $from; do
  [[ " ${PHASES[*]} " == *" $p "* ]] || fail "unknown phase: $p"
done
[[ $EUID -eq 0 ]] || sudo -v || fail "sudo is required"
if [[ "$rollback" == "1" ]]; then flasher_restore; do_rollback; exit 0; fi

started=0; [[ -n "$from" ]] || started=1
for p in "${PHASES[@]}"; do
  [[ "$p" != "$from" ]] || started=1
  if [[ -n "$only" ]]; then [[ "$p" == "$only" ]] || continue; else [[ "$started" == "1" ]] || continue; fi
  "phase_$p"
done
printf '\nDone.\n'
