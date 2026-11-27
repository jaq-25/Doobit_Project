#!/usr/bin/env python3
"""Gather the Doobit source files on the Pi into a clean folder you can publish on GitHub.

Run on the Pi:   sudo python3 collect_foss.py

It only READS the Pi. It creates ~/doobit-public-<time>/ containing:
    repo/              what goes to GitHub
    repo.zip           the same, to copy to your laptop
    REPORT.txt         what was left out and what you must check (do NOT upload this)
Nothing is uploaded anywhere.

How it stays safe:
  * allow-list: only known source file types are copied; databases, .env, keys, backups never are
  * Cloudflare credentials are never read; config.yml becomes an example with IDs removed
  * secret-looking values in service files are replaced
  * every copied file is scanned; a file holding a real-looking secret is withheld
A scan cannot catch everything, so read the report and skim the files before publishing.
"""
import argparse
import os
import pwd
import re
import shutil
import sys
import time
from pathlib import Path

SOURCE_TYPES = {".py", ".html", ".css", ".js", ".mjs", ".svg", ".png", ".jpg", ".jpeg", ".webp", ".json",
                ".txt", ".md", ".sh", ".toml", ".cfg", ".yml", ".yaml", ".ino", ".h", ".cpp"}
KEEP_NAMES = {"LICENSE", "NOTICE", "COPYING", "README", ".gitignore"}
SKIP_DIRS = {".venv", "venv", "__pycache__", ".git", "node_modules", "instance", ".ssh", ".cache"}
NEVER_RE = re.compile(r"(^\.env|\.env$|\.db($|-)|\.sqlite|\.pem$|\.key$|\.log$|\.bak|credential|secret.*\.json$|"
                      r"^cert\.|id_rsa|id_ed25519)", re.I)
MAX_BYTES = 5 * 1024 * 1024

# Strong matches: the file is withheld.
BLOCK = {
    "private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "Cloudflare tunnel secret": r"[\"']?TunnelSecret[\"']?\s*:\s*[\"'][A-Za-z0-9+/=]{20,}",
    "GitHub token": r"\b(ghp|gho|ghs)_[A-Za-z0-9]{30,}|\bgithub_pat_[A-Za-z0-9_]{40,}",
    "AWS key": r"\bAKIA[0-9A-Z]{16}\b",
    "signed token (JWT / tunnel token)": r"\beyJ[A-Za-z0-9_-]{30,}(\.[A-Za-z0-9_-]{10,}){2}|\beyJh[A-Za-z0-9+/=]{100,}",
    "Tailscale key": r"\btskey-[A-Za-z0-9-]{10,}",
}
# Weak matches: copied, but listed with the line number for you to judge.
REVIEW = {
    "possible hard-coded password/token": r"(?i)(password|passwd|secret|token|api_?key|ssid)\w*[\"']?\s*[:=]\s*[\"'][^\"'\s$<{]{6,}[\"']",
    "old fixed portal password": r"doobit123",
    "home network address": r"\b(192\.168\.\d{1,3}\.\d{1,3}|10\.\d{1,3}\.\d{1,3}\.\d{1,3}|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3})\b",
    "email address": r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.(com|net|org|au|io|edu)\b",
}

README = """# Doobit

[fill in here repo/README.md : what a Doobit is]

## Layout
| Folder | What it is |
|---|---|
| `server/` | score and canvas server (Flask), website and landing page |
| `flasher/` | browser firmware installer site |
| `firmware/` | Arduino source for the Waveshare ESP32-S3-Matrix |
| `deploy/` | Raspberry Pi service files, tunnel example and deploy scripts |

## Build your own
[fill in here repo/README.md : parts, flashing steps, server setup]

## Licence
See `LICENSE`. Third-party code keeps its own licence. Team names and logos belong to their owners.
"""
GITIGNORE = ".venv/\n__pycache__/\n*.pyc\n.env\n*.db\n*.db-*\n*.pem\n*.key\nconfig.yml\n*.bin\n*.zip\n*.tgz\n"


class Collector:
    def __init__(self, root, repo):
        self.root, self.repo = root, repo
        self.copied, self.blocked, self.review, self.skipped, self.missing = [], [], [], [], []

    def real(self, path):
        """A Pi path, moved under --root (used for testing)."""
        return self.root / str(path).lstrip("/")

    def scan(self, data, rel):
        text = data.decode("utf-8", "replace")
        for label, pattern in BLOCK.items():
            if re.search(pattern, text):
                self.blocked.append(f"{rel}  ({label})")
                return False
        if "/vendor/" in rel:
            return True
        for number, line in enumerate(text.splitlines(), 1):
            for label, pattern in REVIEW.items():
                if re.search(pattern, line):
                    self.review.append(f"{rel}:{number}  {label}")
        if rel.lower().endswith((".jpg", ".jpeg", ".webp")) and b"Exif" in data[:65536]:
            self.review.append(f"{rel}  photo has camera details (may include location): re-export without them")
        return True

    def write(self, data, rel):
        if not self.scan(data, rel):
            return
        target = self.repo / rel
        if target.exists():
            if target.read_bytes() != data:
                self.skipped.append(f"{rel}  (a second, different file with this name was ignored)")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        self.copied.append(rel)

    def copy(self, source, rel):
        if source.is_symlink():
            self.skipped.append(f"{source}  (link)")
        elif NEVER_RE.search(source.name):
            self.skipped.append(f"{source}  (private file type)")
        elif source.suffix.lower() not in SOURCE_TYPES and source.name not in KEEP_NAMES:
            self.skipped.append(f"{source}  (not a source file)")
        elif source.stat().st_size > MAX_BYTES:
            self.skipped.append(f"{source}  (over 5 MB)")
        else:
            self.write(source.read_bytes(), rel)

    def tree(self, pi_path, dest):
        top = self.real(pi_path)
        if not top.is_dir():
            self.missing.append(pi_path)
            return
        for folder, dirs, files in os.walk(top):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for name in sorted(files):
                source = Path(folder) / name
                self.copy(source, f"{dest}/{source.relative_to(top).as_posix()}")

    def services(self):
        base = self.real("/etc/systemd/system")
        units = [*base.glob("doobit*.service"), *base.glob("doobit*.service.d/*.conf"),
                 *base.glob("cloudflared.service.d/*.conf")]      # not cloudflared.service: may hold a token
        if not units:
            self.missing.append("/etc/systemd/system/doobit*.service")
        secret = re.compile(r"(?im)\b(\w*(SECRET|TOKEN|PASSWORD|PASSWD|KEY|SALT|PEPPER)\w*)=(?!/)[^\s\"']+")
        for unit in sorted(units):
            text = unit.read_text(errors="replace")
            text = secret.sub(r"\1=CHANGE_ME", text)
            self.write(text.encode(), f"deploy/systemd/{unit.relative_to(base).as_posix()}")

    def tunnel(self):
        config = self.real("/etc/cloudflared/config.yml")
        if not config.is_file():
            self.missing.append("/etc/cloudflared/config.yml")
            return
        text = config.read_text(errors="replace")
        text = re.sub(r"(?m)^(\s*tunnel:).*$", r"\1 YOUR-TUNNEL-ID", text)
        text = re.sub(r"(?m)^(\s*credentials-file:).*$", r"\1 /etc/cloudflared/YOUR-TUNNEL-ID.json", text)
        text = re.sub(r"[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", "YOUR-TUNNEL-ID", text)
        self.write(text.encode(), "deploy/cloudflared/config.example.yml")

    def home(self, pi_home):
        """Your scripts and any Arduino sketches. Everything else in your home folder is ignored."""
        top = self.real(pi_home)
        if not top.is_dir():
            self.missing.append(pi_home)
            return
        for pattern in ("deploy_*.sh", "pi_setup.sh", "cleanup_pi.py", "collect_foss.py"):
            for source in sorted(top.glob(pattern)):
                if pattern == "collect_foss.py":     # its own patterns would trip the scan
                    target = self.repo / "deploy/scripts" / source.name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
                    self.copied.append(f"deploy/scripts/{source.name}")
                else:
                    self.copy(source, f"deploy/scripts/{source.name}")
        for folder, dirs, files in os.walk(top):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith((".", "doobit-public-"))
                             and d != "recovery")
            if any(f.endswith(".ino") for f in files):
                for name in sorted(files):
                    if Path(name).suffix in {".ino", ".h", ".cpp"}:
                        source = Path(folder) / name
                        sketch = Path(name).stem if Path(folder) == top else Path(folder).name
                        self.copy(source, f"firmware/{sketch}/{name}")

    def report(self):
        def section(title, rows):
            return [f"\n== {title} ({len(rows)}) =="] + ([f"  {r}" for r in rows] or ["  none"])

        todo = []
        if not any(Path(r).name.split(".")[0] in ("LICENSE", "COPYING") and "/" not in r for r in self.copied):
            todo.append("ADD A LICENCE. Without one the code is visible but NOT open source. On GitHub: Add file > "
                        "name it LICENSE > Choose a license template (MIT = anyone may reuse; GPL-3.0 = changes stay open).")
        if not any(r.endswith(".ino") for r in self.copied):
            todo.append("NO FIRMWARE SOURCE found on the Pi. Copy the .ino that matches your flasher's binary into repo/firmware/.")
        todo.append("Firmware .bin files are left out on purpose; attach them to a GitHub Release if you want them public.")
        todo.append("Check third-party code (esp-web-tools, any Waveshare files) still carries its licence.")
        todo.append("Fill in the gaps in repo/README.md.")
        lines = ["Doobit public-source report. Keep this file private."]
        lines += section("DO THESE", todo)
        lines += section("WITHHELD: real-looking secret. Remove it at the source, change that secret, re-run", self.blocked)
        lines += section("CHECK BY EYE (copied)", self.review)
        lines += section("Expected but not found", self.missing)
        lines += section("Left out", self.skipped)
        lines += section("Copied", self.copied)
        return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Collect publishable Doobit files.")
    parser.add_argument("--root", default="/", help="treat this folder as the Pi's / (for testing)")
    parser.add_argument("--home", help="your home folder (default: the user who ran sudo)")
    parser.add_argument("--out", help="output folder (must not exist yet)")
    args = parser.parse_args()
    if args.root == "/" and os.geteuid() != 0:
        sys.exit("Run with sudo: /opt/doobit is closed to your normal user.\n   sudo python3 collect_foss.py")
    user = pwd.getpwnam(os.environ.get("SUDO_USER") or pwd.getpwuid(os.geteuid()).pw_name)
    home = args.home or user.pw_dir
    out = Path(args.out) if args.out else Path(home if args.root == "/" else ".") / time.strftime("doobit-public-%Y%m%d-%H%M%S")
    os.umask(0o077)
    out.mkdir()
    repo = out / "repo"
    repo.mkdir()
    job = Collector(Path(args.root), repo)
    job.tree("/opt/doobit", "server")
    job.tree("/opt/doobit-flasher", "flasher")
    job.services()
    job.tunnel()
    job.home(home)
    for name, text in (("README.md", README), (".gitignore", GITIGNORE)):
        if not (repo / name).exists():
            (repo / name).write_text(text)
    (out / "REPORT.txt").write_text(job.report())
    shutil.make_archive(str(out / "repo"), "zip", repo)
    if os.geteuid() == 0:
        for path in (out, *out.rglob("*")):
            os.chown(path, user.pw_uid, user.pw_gid)
    print(f"Copied {len(job.copied)} files, withheld {len(job.blocked)}, {len(job.review)} lines to check.")
    print(f"Folder : {out}")
    print(f"Read   : less {out}/REPORT.txt")
    if not job.copied or "/opt/doobit" in job.missing:
        sys.exit("WARNING: the server code was not found. See REPORT.txt.")


if __name__ == "__main__":
    main()
