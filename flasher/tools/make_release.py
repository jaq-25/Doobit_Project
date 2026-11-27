#!/usr/bin/env python3
"""Build dist/doobit-flasher.zip, the single file deploy_flasher.sh installs.

    py tools\\make_release.py        (Windows)       python3 tools/make_release.py

Works the same on Windows, Mac and Linux. (PowerShell's Compress-Archive is avoided on purpose:
older versions write backslashes into the zip, which Linux then unpacks as one odd file name.)
Refuses to build if the firmware catalogue is empty or any published file fails verification.
"""
from __future__ import annotations

import hashlib
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from catalog import load_catalog  # noqa: E402

SKIP_DIRS = {"__pycache__", ".git", "dist", ".venv", ".idea", ".vscode"}
SKIP_SUFFIXES = {".pyc", ".pyo", ".tmp", ".bak"}


def main() -> int:
    usable, problems = load_catalog(ROOT / "firmware")
    for problem in problems:
        print(f"PROBLEM  {problem}", file=sys.stderr)
    if not usable or problems:
        print("Not building: publish firmware first (tools/manage_firmware.py add ...) and make sure "
              "'tools/manage_firmware.py check' says OK.", file=sys.stderr)
        return 1

    out_dir = ROOT / "dist"
    out_dir.mkdir(exist_ok=True)
    target = out_dir / "doobit-flasher.zip"
    count = 0
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(ROOT.rglob("*")):
            rel = path.relative_to(ROOT)
            if not path.is_file() or SKIP_DIRS & set(rel.parts) or path.suffix in SKIP_SUFFIXES:
                continue
            info = zipfile.ZipInfo.from_file(path, f"doobit-flasher/{rel.as_posix()}")
            info.compress_type = zipfile.ZIP_DEFLATED
            executable = path.suffix == ".sh" or rel.parts[0] == "tools"
            info.external_attr = (0o755 if executable else 0o644) << 16
            zf.writestr(info, path.read_bytes())
            count += 1
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    print(f"built {target}  ({count} files, {target.stat().st_size / 1048576:.1f} MB)")
    print("firmware: " + ", ".join(f"{fw.label} {fw.version}" for fw in usable))
    print(f"sha256 {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
