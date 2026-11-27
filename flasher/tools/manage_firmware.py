#!/usr/bin/env python3
"""Publish, list, check and remove the firmware the website offers.

    manage_firmware.py add  doobit.ino.merged.bin --id afl --label AFL \
                            --description "Australian Football League" --version 1.0.0
    manage_firmware.py list
    manage_firmware.py check          (exit 1 if nothing usable, or anything is wrong)
    manage_firmware.py remove nba

"add" refuses a file that is not a merged ESP32-S3 image, so a wrong export is caught here,
on your desk, not on a customer's. Re-adding an id replaces that sport's firmware.
Use --firmware-dir to work on a folder other than ../firmware.
"""
from __future__ import annotations

import argparse
import datetime
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from catalog import (  # noqa: E402
    CATALOG_NAME, CHIP_FAMILY, ID_RE, VERSION_RE, Firmware, load_catalog, save_catalog,
    sha256_of, validate_merged_image,
)


def _die(message: str, code: int = 1) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(code)


def _read_entries(directory: Path) -> list[Firmware]:
    """The catalogue as written (including entries whose files are currently broken)."""
    import json
    path = directory / CATALOG_NAME
    if not path.is_file():
        return []
    doc = json.loads(path.read_text(encoding="utf-8"))
    return [Firmware(**raw) for raw in doc.get("firmware", [])]


def cmd_add(args: argparse.Namespace, directory: Path) -> int:
    source = Path(args.bin)
    if not source.is_file():
        _die(f"{source} does not exist")
    if not ID_RE.match(args.id):
        _die("--id must be lowercase letters, digits and dashes, e.g. 'afl' or 'nba'")
    if not VERSION_RE.match(args.version):
        _die("--version may only contain letters, digits and . + -")
    if len(args.label) > 40 or len(args.description) > 160:
        _die("--label is limited to 40 characters and --description to 160")
    released = args.released or datetime.date.today().isoformat()
    try:
        datetime.date.fromisoformat(released)
    except ValueError:
        _die("--released must look like 2026-10-26")

    data = source.read_bytes()
    problems = validate_merged_image(data)
    if problems:
        print(f"{source.name} cannot be published:", file=sys.stderr)
        for problem in problems:
            print(f"  - {problem}", file=sys.stderr)
        print("The Arduino IDE does not write a merged file: combine its bootloader, partitions, boot_app0 and "
              "program with esptool merge-bin (README, Part 2), then add the resulting .merged.bin.", file=sys.stderr)
        return 1

    digest = sha256_of(data)
    directory.mkdir(parents=True, exist_ok=True)
    entries = _read_entries(directory)
    existing = next((e for e in entries if e.id == args.id), None)
    if existing and existing.version == args.version and existing.sha256 != digest and not args.force:
        _die(f"{args.id} {args.version} is already published with different contents. "
             "Bump --version, or pass --force if you really mean to replace it.")

    filename = f"doobit-{args.id}-{args.version}.bin"
    target = directory / filename
    shutil.copyfile(source, target)
    os.chmod(target, 0o644)

    entry = Firmware(args.id, args.label, args.description, args.version, filename, digest, len(data), released)
    if existing:
        entries = [entry if e.id == args.id else e for e in entries]
        if existing.file != filename and not any(e.file == existing.file for e in entries):
            (directory / existing.file).unlink(missing_ok=True)
    else:
        entries.append(entry)
    save_catalog(directory, entries)

    print(f"published {args.label} {args.version}: {filename}")
    print(f"  {len(data):,} bytes   sha256 {digest}")
    return 0


def cmd_remove(args: argparse.Namespace, directory: Path) -> int:
    entries = _read_entries(directory)
    gone = next((e for e in entries if e.id == args.id), None)
    if gone is None:
        _die(f"no firmware with id '{args.id}'")
    entries = [e for e in entries if e.id != args.id]
    save_catalog(directory, entries)
    if not any(e.file == gone.file for e in entries):
        (directory / gone.file).unlink(missing_ok=True)
    print(f"removed {gone.label} {gone.version}")
    return 0


def cmd_list(_args: argparse.Namespace, directory: Path) -> int:
    usable, problems = load_catalog(directory)
    if not usable:
        print("nothing published")
    for fw in usable:
        print(f"{fw.id:<10} {fw.label:<14} v{fw.version:<10} {fw.released}  {fw.size:>9,} bytes  {fw.sha256[:12]}")
    for problem in problems:
        print(f"PROBLEM  {problem}", file=sys.stderr)
    return 0


def cmd_check(_args: argparse.Namespace, directory: Path) -> int:
    usable, problems = load_catalog(directory)
    for problem in problems:
        print(f"PROBLEM  {problem}", file=sys.stderr)
    if not usable:
        print("FAIL: the catalogue offers no firmware", file=sys.stderr)
        return 1
    if problems:
        print(f"FAIL: {len(problems)} problem(s) above", file=sys.stderr)
        return 1
    names = ", ".join(f"{fw.label} {fw.version}" for fw in usable)
    print(f"OK: {len(usable)} firmware ready for {CHIP_FAMILY}: {names}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--firmware-dir", default=os.environ.get("DOOBIT_FIRMWARE_DIR", str(ROOT / "firmware")))
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="publish a merged .bin")
    add.add_argument("bin")
    add.add_argument("--id", required=True, help="short name used in the URL, e.g. afl")
    add.add_argument("--label", required=True, help="what the button says, e.g. AFL")
    add.add_argument("--description", required=True, help="one line under the label")
    add.add_argument("--version", required=True)
    add.add_argument("--released", help="YYYY-MM-DD (default: today)")
    add.add_argument("--force", action="store_true", help="replace an already published version")
    add.set_defaults(func=cmd_add)

    remove = sub.add_parser("remove", help="stop offering a sport")
    remove.add_argument("id")
    remove.set_defaults(func=cmd_remove)

    sub.add_parser("list", help="show what is published").set_defaults(func=cmd_list)
    sub.add_parser("check", help="verify every published file").set_defaults(func=cmd_check)

    args = parser.parse_args(argv)
    return args.func(args, Path(args.firmware_dir))


if __name__ == "__main__":
    raise SystemExit(main())
