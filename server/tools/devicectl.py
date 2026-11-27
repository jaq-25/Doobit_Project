#!/usr/bin/env python3
"""Look after enrolled boards. On the Pi, run it through the wrapper deploy_v2.sh installs:

    doobit-devices list [N]                newest N boards (default 20)
    doobit-devices target <id> <target>    e.g.  league:nba   league:afl:Carlton
    doobit-devices revoke <id>             that board gets 401s, then enrols again as a new one
    doobit-devices backup <file>           safe copy of the database (fine while the server runs)

<id> is the 8-letter id from `list`. The database is the file in $DOOBIT_DB.
"""
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from devices import targets                  # noqa: E402
from devices.store import DeviceStore        # noqa: E402
from providers.registry import PROVIDERS     # noqa: E402


def ago(then, now):
    seconds = max(0, int(now - then))
    for size, unit in ((86400, "d"), (3600, "h"), (60, "m")):
        if seconds >= size:
            return f"{seconds // size}{unit} ago"
    return "just now"


def cmd_list(store, args):
    limit = int(args[0]) if args else 20
    now = time.time()
    row = "{:<10}{:<34}{:<18}{:<12}{:<9}{}"
    print(f"{store.count()} board(s) registered; newest {limit}:\n")
    print(row.format("ID", "TARGET", "FIRMWARE", "LAST SEEN", "CLAIMED", "CREATED"))
    for d in store.recent(limit):
        print(row.format(d.public_id, d.target, d.fw or "-", ago(d.last_seen, now),
                         "yes" if d.owner_id else "-", ago(d.created_at, now)))
    return 0


def cmd_target(store, args):
    if len(args) != 2:
        return usage()
    public_id, target = args
    if not targets.is_valid(target):
        print(f"'{target}' is not a valid target. Try league:<one of {', '.join(sorted(PROVIDERS))}>[:team]")
        return 1
    if not store.set_target(public_id, target):
        print(f"no board with id '{public_id}' (see: list)")
        return 1
    print(f"{public_id} now shows {target} (takes effect on its next poll)")
    return 0


def cmd_revoke(store, args):
    if len(args) != 1:
        return usage()
    if not store.revoke(args[0]):
        print(f"no active board with id '{args[0]}'")
        return 1
    print(f"{args[0]} revoked; it will get 401s and enrol again as a new board")
    return 0


def cmd_backup(store, args):
    if len(args) != 1:
        return usage()
    store.backup(args[0])
    os.chmod(args[0], 0o600)
    print(f"database copied to {args[0]}")
    return 0


COMMANDS = {"list": cmd_list, "target": cmd_target, "revoke": cmd_revoke, "backup": cmd_backup}


def usage():
    print(__doc__)
    return 2


def main(argv):
    if not argv or argv[0] not in COMMANDS:
        return usage()
    store = DeviceStore(os.environ.get("DOOBIT_DB", "doobit.db"))
    try:
        return COMMANDS[argv[0]](store, argv[1:])
    finally:
        store.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
