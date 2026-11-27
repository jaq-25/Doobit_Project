#!/usr/bin/env python3
"""Clear old Doobit release files off the Pi. Run it BEFORE collect_foss.py.

    sudo python3 cleanup_pi.py                      show what would go (changes nothing)
    sudo python3 cleanup_pi.py --apply              back it all up, then remove it
    sudo python3 cleanup_pi.py --restore FILE       put a backup back

Removes only what these rules match:
  * your home folder: old deploy_*.sh, doobit*.zip, old-home-page-*.html, doobit-public-*, __pycache__
  * superseded website files, and only if nothing live still names them
  * firmware .bin files the installer's catalogue does not name
  * leftover scratch folders and test database copies from deploys
  * installer backups beyond the newest 2 of each kind
It never touches your database, /etc, tunnel credentials, ~/recovery, Python environments or server code.
Everything removed goes into one archive first; if a site stops answering, it is put back automatically.
"""
import argparse
import os
import pwd
import re
import shutil
import sys
import tarfile
import time
import urllib.error
import urllib.request
from pathlib import Path

KEEP_HOME = {"deploy_header.sh", "doobit-header-patch.zip",      # newest release (needed for --rollback)
             "deploy_flasher.sh", "pi_setup.sh",                  # still how you update the installer / rebuild
             "cleanup_pi.py", "collect_foss.py"}
HOME_PATTERNS = ("deploy_*.sh", "doobit*.zip", "old-home-page-*.html", "doobit-public-*", "__pycache__")
OLD_WEB = {
    "opt/doobit": [f"devices/home/{n}" for n in ("home.css", "home.js", "landing.css", "doobit-mark.svg",
                   "header.css", "header-v3.css", "header-v3.js")],
    "opt/doobit-flasher": ["static/css/dbh.css", "static/css/dbh-v3.css", "static/js/dbh-v3.js"],
}
PAGES = ("http://127.0.0.1:8000/v1/leagues", "http://127.0.0.1:8000/", "http://127.0.0.1:8000/app/",
         "http://127.0.0.1:8001/healthz", "http://127.0.0.1:8001/")
BACKUPS = "var/backups/doobit-cleanup"


def used_by(app, name, ignore):
    """The first live file that still mentions this file name, or None."""
    pattern = re.compile(r"(?<![\w-])" + re.escape(name) + r"(?![\w-])")
    for folder, dirs, files in os.walk(app):
        dirs[:] = [d for d in dirs if d not in (".venv", "__pycache__", "tests")]
        for file in files:
            path = Path(folder) / file
            if path in ignore or path.suffix not in (".py", ".html", ".js", ".css", ".json"):
                continue
            if pattern.search(path.read_text(errors="replace")):
                return path
    return None


def find(root, home):
    """Returns ([(path, reason)], [notes about things kept])."""
    gone, kept = [], []
    for pattern in HOME_PATTERNS:
        for path in sorted(home.glob(pattern)):
            if path.name not in KEEP_HOME:
                gone.append((path, "old release file in your home folder"))
    for app_name, names in OLD_WEB.items():
        app = root / app_name
        present = [app / n for n in names if (app / n).is_file()]
        for path in present:
            user = used_by(app, path.name, set(present))
            if user:
                kept.append(f"{path}  (still used by {user.name})")
            else:
                gone.append((path, "superseded website file"))
    firmware = root / "opt/doobit-flasher/firmware"
    catalog = firmware / "catalog.json"
    if catalog.is_file():
        text = catalog.read_text(errors="replace")
        bins = sorted(firmware.glob("*.bin"))
        if any(b.name in text for b in bins):
            gone += [(b, "firmware not in the catalogue") for b in bins if b.name not in text]
        elif bins:
            kept.append(f"{firmware}/*.bin  (the catalogue names none of them by file, so all are kept)")
    for pattern in ("var/tmp/doobit-stage*", "var/tmp/doobit-flasher-*", "var/lib/doobit/upgrade-test.db*"):
        gone += [(p, "deploy leftover") for p in sorted(root.glob(pattern))]
    backups = root / "var/backups/doobit-flasher"
    for prefix in ("flasher-code", "pages-flasher", "polish-flasher", "header-flasher"):
        old = sorted(backups.glob(prefix + "-*.tgz"), key=lambda p: p.name, reverse=True)[2:]
        gone += [(p, "older installer backup") for p in old]
    return gone, kept


def size(path):
    if path.is_dir() and not path.is_symlink():
        return sum(f.lstat().st_size for f in path.rglob("*"))
    return path.lstat().st_size


def status(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as reply:
            return reply.status
    except urllib.error.HTTPError as error:
        return error.code
    except OSError:
        return 0


def snapshot():
    """Status of each page, plus every /home/ file the landing and app pages load."""
    urls = list(PAGES)
    for page in PAGES[1:3]:
        try:
            with urllib.request.urlopen(page, timeout=10) as reply:
                body = re.sub(r"<!--.*?-->", "", reply.read().decode("utf-8", "replace"), flags=re.S)
        except OSError:
            continue
        urls += ["http://127.0.0.1:8000" + n for n in re.findall(r'(?:src|href)="(/home/[^"]+)"', body)]
    return {url: status(url) for url in urls}


def restore(root, archive):
    with tarfile.open(archive) as tar:
        options = {"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}
        tar.extractall(root, **options)
    print(f"Restored from {archive}")


def main():
    parser = argparse.ArgumentParser(description="Remove old Doobit files from the Pi.")
    parser.add_argument("--apply", action="store_true", help="back up and remove (default: only list)")
    parser.add_argument("--restore", metavar="FILE", help="put a cleanup archive back")
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    parser.add_argument("--root", default="/", help="treat this folder as the Pi's / (for testing)")
    parser.add_argument("--home", help="your home folder (default: the user who ran sudo)")
    args = parser.parse_args()
    root = Path(args.root).resolve()
    live = str(root) == "/"
    if live and os.geteuid() != 0:
        sys.exit("Run with sudo:  sudo python3 cleanup_pi.py")
    if args.restore:
        restore(root, args.restore)
        return
    user = pwd.getpwnam(os.environ.get("SUDO_USER") or pwd.getpwuid(os.geteuid()).pw_name)
    home = root / (args.home or user.pw_dir).lstrip("/")
    gone, kept = find(root, home)
    for line in kept:
        print(f"KEEP    {line}")
    if not gone:
        print("Nothing old to remove.")
        return
    for path, reason in gone:
        print(f"REMOVE  {path}  [{reason}, {size(path) // 1024} KB]")
    print(f"\n{len(gone)} item(s), {sum(size(p) for p, _ in gone) // 1024} KB.")
    if not args.apply:
        print("Nothing was changed. To remove these:  sudo python3 cleanup_pi.py --apply")
        return
    if not args.yes and input("Type yes to back up and remove them: ").strip().lower() != "yes":
        sys.exit("Cancelled. Nothing was changed.")
    before = snapshot() if live else {}
    folder = root / BACKUPS
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / time.strftime("cleanup-%Y%m%d-%H%M%S.tar.gz")
    old_mask = os.umask(0o077)
    with tarfile.open(archive, "x:gz") as tar:
        for path, _ in gone:
            tar.add(path, arcname=path.relative_to(root).as_posix())
    os.umask(old_mask)
    with tarfile.open(archive) as tar:
        tar.getmembers()                       # reading it back proves it is complete
    print(f"Backup: {archive}")
    for path, _ in gone:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink()
    worse = [url for url, code in before.items() if code == 200 and status(url) != 200]
    if worse:
        restore(root, archive)
        sys.exit("These stopped answering, so everything was put back:\n  " + "\n  ".join(worse))
    if live:
        print(f"Sites checked: {sum(c == 200 for c in before.values())} page(s) that worked before still work.")
    print(f"Done. To undo:  sudo python3 cleanup_pi.py --restore {archive}")


if __name__ == "__main__":
    main()
