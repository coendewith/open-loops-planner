#!/usr/bin/env python3
"""Read-only checks for planner refreshes and explicit manual runs.

python3 handoff.py protect overview.json messages.json
python3 handoff.py select overview.json messages.json > selection.json
python3 handoff.py verify overview.json messages.json selection.json

Use fresh ROWS snapshots of Overview!F3:O and Messages!A3:F with the same
render options throughout a run. A selection records IDs and hashes only.
"""
import hashlib
import json
from pathlib import Path
import re
import sys

import message_rows


def _index(rows, column, label):
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], list) or (
            len(rows[0]) <= column or rows[0][column] != "ID"):
        raise ValueError(f"{label} needs its ID header")
    result = {}
    for row in rows[1:]:
        if not isinstance(row, list) or len(row) <= column:
            raise ValueError(f"Missing ID in {label}")
        iid = row[column]
        if not isinstance(iid, str) or not iid.strip() or iid in result:
            raise ValueError(f"Missing or duplicate ID in {label}")
        result[iid] = row
    return result


def _checked(value):
    if value is True or value == "TRUE":
        return True
    if value is False or value in ("FALSE", "", None):
        return False
    raise ValueError("Invalid checkbox in Overview O")


def _read(overview, messages, old_rows):
    if isinstance(overview, dict):
        if overview.get("majorDimension", "ROWS") != "ROWS" or not re.fullmatch(
                r"(?:Overview|'Overview')!F3:O[0-9]*", overview.get("range", "Overview!F3:O")):
            raise ValueError("Read Overview!F3:O by rows")
        overview = overview.get("values")
    if (not isinstance(overview, list) or not overview or not isinstance(overview[0], list)
            or len(overview[0]) != 10):
        raise ValueError("Read Overview!F3:O including the checkbox header")
    normalized = [overview[0]]
    for n, row in enumerate(overview[1:], 4):
        if not isinstance(row, list) or len(row) > 10:
            raise ValueError(f"Malformed Overview row {n}")
        row = row + [""] * (10 - len(row))
        row[9] = _checked(row[9])
        if not row[9] and all(c in ("", None) for c in row[:9]):
            continue
        # Only trailing blanks are safe. The patch indexes physical sheet rows.
        if n != len(normalized) + 3:
            raise ValueError("Gap in Overview IDs")
        normalized.append(row)
    tasks = _index(normalized, 7, "Overview!F3:O")
    old = _index(old_rows, 12, "sheet_live.json Loops")
    if tasks.keys() != old.keys():
        raise ValueError("Overview IDs differ from sheet_live.json")
    drafts = {iid: row for iid, (_, row) in message_rows._snapshot(messages).items()}
    if drafts.keys() != {iid for iid, row in old.items() if row[3]}:
        raise ValueError("Messages IDs differ from sheet_live.json")
    for iid, row in drafts.items():
        recipient = old[iid][4]
        if row[0] not in (recipient, message_rows._recipient(recipient)):
            raise ValueError(f"Check Messages recipient for {iid}")
    return tasks, drafts, old


def _base(iid):
    return iid.split("#", 1)[0]


def _protected(tasks, drafts, old):
    families = set()
    for iid, task in tasks.items():
        draft = drafts.get(iid)
        if task[9] or any(v not in ("", None) for v in task[:2]) or (draft and (
                draft[1] != old[iid][3].removeprefix("'") or any(v not in ("", None) for v in draft[2:4]))):
            families.add(_base(iid))
    return families


def protect(overview, messages, old_rows):
    tasks, drafts, old = _read(overview, messages, old_rows)
    families = _protected(tasks, drafts, old)
    return [iid for iid in tasks if _base(iid) in families]


def _digest(data):
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def _capture(tasks, drafts, old):
    selected = {}
    for iid, task in tasks.items():
        if not task[9]:
            continue
        draft = drafts.get(iid, [])[:4]
        # Exclude volatile navigation links and use the actual B body instead
        # of saved D. A verified text-only sync may advance D between passes.
        inputs = [iid, task[:8], task[9], old[iid][:3], old[iid][4:]]
        selected[iid] = {"fingerprint": _digest([inputs, draft]),
                         "closure": _digest([inputs, draft[:2]])}
    return {"selected": selected}


def selected_actions(tasks, drafts, selected):
    result = {}
    for iid in selected:
        actions = {tasks[iid][0]}
        if iid in drafts:
            actions.add(drafts[iid][2])
        actions -= {"", None}
        if len(actions) > 1:
            raise ValueError(f"Conflicting actions on selected task: {iid}")
        result[iid] = next(iter(actions), "")
    return result


def select(overview, messages, old_rows):
    tasks, drafts, old = _read(overview, messages, old_rows)
    selection = _capture(tasks, drafts, old)
    selected_actions(tasks, drafts, selection["selected"])
    return selection


def guard(overview, messages, old_rows, new_rows, selection=None):
    """Return IDs in physical row order, raising ValueError before an unsafe write."""
    tasks, drafts, old = _read(overview, messages, old_rows)
    new = _index(new_rows, 12, "sheet_rows.json Loops")
    changed = {iid for iid in old.keys() | new.keys() if old.get(iid) != new.get(iid)}
    if selection is None:
        families = _protected(tasks, drafts, old)
        blocked = {iid for iid in changed if _base(iid) in families}
    else:
        if not isinstance(selection, dict) or not isinstance(selection.get("selected"), dict):
            raise ValueError("Invalid selection file")
        selected = selection["selected"]
        current = _capture(tasks, drafts, old)["selected"]
        for iid, saved in selected.items():
            if iid not in current:
                raise ValueError(f"Missing or unchecked selection: {iid}")
            if (not isinstance(saved, dict) or set(saved) != {"fingerprint", "closure"}
                    or not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v) for v in saved.values())):
                raise ValueError(f"Malformed selection: {iid}")
            if saved == current[iid]:
                continue
            # Only a verified closure can clear both message controls before
            # removing a draft. The body, recipient and Overview must still match.
            if (iid not in new and iid in drafts and all(v in ("", None) for v in drafts[iid][2:4])
                    and saved.get("closure") == current[iid]["closure"]):
                continue
            raise ValueError(f"Selected input changed: {iid}")
        blocked = changed - selected.keys()
        closing = {_base(iid) for iid in old.keys() - new.keys()}
        blocked.update(iid for iid in old if _base(iid) in closing and iid not in selected)
    if blocked:
        raise ValueError("Changes outside allowed rows: " + ", ".join(sorted(blocked)))
    return list(tasks)


def verify(overview, messages, old_rows, selection):
    if selection is None:
        raise ValueError("Missing selection")
    guard(overview, messages, old_rows, old_rows, selection)
    return list(selection["selected"])


def main(args):
    if not args or len(args) != {"select": 3, "protect": 3, "verify": 4}.get(args[0]):
        sys.exit(__doc__)
    old = json.loads(Path(__file__).with_name("sheet_live.json").read_text())["Loops"]
    data = [json.loads(Path(path).read_text()) for path in args[1:]]
    operation = {"select": select, "protect": protect, "verify": verify}[args[0]]
    print(json.dumps(operation(data[0], data[1], old, *data[2:]), ensure_ascii=False))


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(f"STOP: {exc}")
