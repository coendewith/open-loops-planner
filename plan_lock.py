#!/usr/bin/env python3
"""Cooperative six-hour lease shared by the manual and daily planner runs.

Acquire before reading editable rows. Keep the token and release it on every
exit path. A run that outlives its lease must stop writing and start afresh.
"""
import fcntl
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
import time


HERE = Path(__file__).resolve().parent
LEASE = HERE / ".plan_lock.json"
TTL = 6 * 60 * 60


def main(args):
    if len(args) != 2 or not (args[0] == "release" or
                              (args[0] == "acquire" and args[1] in ("manual", "daily"))):
        sys.exit("Usage: plan_lock.py acquire {manual,daily} | release TOKEN")
    command, value = args

    # Keep the guard inode stable. Locking the replaceable lease itself would
    # let two contenders both replace the same expired owner's token.
    with (HERE / ".plan_lock.guard").open("a") as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        try:
            owner = json.loads(LEASE.read_text())
        except FileNotFoundError:
            owner = None

        if command == "release":
            if owner is None or value != owner["token"]:
                sys.exit("NOT OWNER")
            LEASE.unlink()
            return

        now = time.time()
        if owner is not None and owner["expires"] > now:
            sys.exit(f"BUSY ({owner['run']})")
        token = secrets.token_hex(16)
        with tempfile.NamedTemporaryFile("w", dir=HERE, prefix=".plan_lock.", delete=False) as tmp:
            json.dump({"token": token, "run": value, "expires": now + TTL}, tmp)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(tmp.name, LEASE)
        print(token)


if __name__ == "__main__":
    main(sys.argv[1:])
