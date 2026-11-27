#!/usr/bin/env python3
"""Add one hostname -> local service rule to a cloudflared config.yml, without disturbing the rest.

    ingress_add.py /etc/cloudflared/config.yml flash.example.com http://127.0.0.1:8001 --out new.yml

Exit codes: 0 = wrote --out with the new rule, 3 = hostname already present (nothing to do),
2 = the file does not look like a config this tool can safely edit (edit it by hand).

It is a text edit on purpose (no YAML library on the Pi, and a round-trip through one would
throw away your comments). The rule goes directly above the final catch-all
("- service: http_status:404"), which cloudflared requires to stay last.
"""
from __future__ import annotations

import argparse
import re
import sys

HOSTNAME_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")
SERVICE_RE = re.compile(r"^http://127\.0\.0\.1:\d{2,5}$")
CATCH_ALL_RE = re.compile(r"^(\s*)-\s*service:\s*http_status:\d{3}\s*$")


class CannotEdit(Exception):
    pass


def add_ingress(text: str, hostname: str, service: str) -> str | None:
    """Return the new file text, or None if the hostname is already routed."""
    if not HOSTNAME_RE.match(hostname):
        raise CannotEdit(f"'{hostname}' is not a valid hostname")
    if not SERVICE_RE.match(service):
        raise CannotEdit(f"'{service}' is not a local http://127.0.0.1:PORT service")

    already = re.compile(r"^\s*-\s*hostname:\s*[\"']?" + re.escape(hostname) + r"[\"']?\s*(#.*)?$", re.M)
    if already.search(text):
        return None

    lines = text.split("\n")
    ingress_at = next((i for i, line in enumerate(lines) if re.match(r"^ingress:\s*(#.*)?$", line)), None)
    if ingress_at is None:
        raise CannotEdit("no top-level 'ingress:' list in the file")
    catch_all_at = None
    for i in range(len(lines) - 1, ingress_at, -1):
        if CATCH_ALL_RE.match(lines[i]):
            catch_all_at = i
            break
    if catch_all_at is None:
        raise CannotEdit("no final catch-all rule ('- service: http_status:404') under 'ingress:'")

    indent = CATCH_ALL_RE.match(lines[catch_all_at]).group(1)
    rule = [f"{indent}- hostname: {hostname}", f"{indent}  service: {service}"]
    return "\n".join(lines[:catch_all_at] + rule + lines[catch_all_at:])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("config")
    parser.add_argument("hostname")
    parser.add_argument("service")
    parser.add_argument("--out", required=True, help="where to write the edited copy (the original is never touched)")
    args = parser.parse_args(argv)
    try:
        with open(args.config, encoding="utf-8") as handle:
            original = handle.read()
        updated = add_ingress(original, args.hostname, args.service)
    except (CannotEdit, OSError) as exc:
        print(f"cannot edit: {exc}", file=sys.stderr)
        return 2
    if updated is None:
        print(f"{args.hostname} is already in {args.config}")
        return 3
    with open(args.out, "w", encoding="utf-8") as handle:
        handle.write(updated)
    print(f"added {args.hostname} -> {args.service}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
