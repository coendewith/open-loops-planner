#!/usr/bin/env python3
"""Reconcile Messages with Loops by full row ID, without writing user controls.

python3 message_rows.py live_messages.json

Supply a fresh get_values result for Messages!A3:F, including hidden IDs.
Unchanged drafts keep all pending input, including a cleared message body.
If closing an edited message, sync and verify the edit while the draft is
still open first.
"""
import json
from pathlib import Path
import re
import sys


HERE = Path(__file__).resolve().parent
SID = 108
FIRST = 2  # zero-based
CAPACITY = 1000
TASK = '=IFNA(HYPERLINK("#gid=100&range=F"&MATCH(INDEX(F:F,ROW()),Overview!M:M,0),"Task →"),"Review")'


def initial_rows(loops):
    """Return A:F in Loops order, encoded for sheet.cell (without headers)."""
    import sheet

    if not loops or len(loops[0]) != 13 or loops[0][12] != "ID":
        raise ValueError("Expected Loops A:M including its header")
    seen, rows = set(), []
    for n, row in enumerate(loops[1:], 2):
        if len(row) != 13 or not isinstance(row[12], str) or not row[12].strip() or row[12] in seen:
            raise ValueError(f"Missing or duplicate Loops ID at row {n}")
        seen.add(row[12])
        if row[3]:
            # Strip exactly one sheet.py text marker, then force literal text
            # even if a raw body begins with '=' or resembles an ISO date.
            body = sheet.t(row[3].removeprefix("'"))
            rows.append([row[4], body, "", "", TASK, row[12]])
    return rows


def _recipient(value):
    """Rendered form of sheet.hyperlink or sheet.t for formatted reads."""
    m = re.fullmatch(r'=HYPERLINK\("[^"]*","(.*)"\)', value, re.DOTALL)
    return m[1].replace('""', '"') if m else value.removeprefix("'")


def _snapshot(live):
    if isinstance(live, dict):
        if live.get("majorDimension", "ROWS") != "ROWS":
            raise ValueError("Read Messages as rows")
        if "range" in live and not re.fullmatch(r"(?:Messages|'Messages')!A3:F(?:1000)?", live["range"]):
            raise ValueError("Read all of Messages!A3:F, without headers")
        live = live.get("values", [] if "range" in live else None)
    if not isinstance(live, list) or len(live) > CAPACITY - FIRST:
        raise ValueError("Expected a complete Messages!A3:F row snapshot")
    rows = {}
    for n, row in enumerate(live, FIRST):
        if not isinstance(row, list) or len(row) > 6:
            raise ValueError(f"Malformed Messages row {n + 1}")
        if all(v in ("", None) for v in row):
            continue
        if len(row) != 6 or not isinstance(row[5], str) or not row[5].strip() or row[5] in rows:
            raise ValueError(f"Missing or duplicate Messages ID at row {n + 1}")
        rows[row[5]] = (n, row)
    return rows


def _write(row, col, data):
    import sheet

    return {"updateCells": {
        "start": {"sheetId": SID, "rowIndex": row, "columnIndex": col},
        "rows": [{"values": [sheet.cell(v) for v in cells]} for cells in data],
        "fields": "userEnteredValue"}}


def _resize(start, end):
    return {"autoResizeDimensions": {"dimensions": {
        "sheetId": SID, "dimension": "ROWS", "startIndex": start, "endIndex": end}}}


def plan(live, old_loops, new_loops, *, rewrites=frozenset()):
    """Keep local snapshots independent of live edits and reject conflicting writes."""
    import sheet

    old = {r[5]: r for r in initial_rows(old_loops)}
    new = {r[5]: r for r in initial_rows(new_loops)}
    rows = _snapshot(live)
    if rows.keys() != old.keys():
        raise ValueError("Messages IDs differ from sheet_live.json: " + ", ".join(sorted(rows.keys() ^ old.keys())))

    requests, deleted = [], []
    start = FIRST
    for iid, (n, row) in rows.items():
        before, after = old[iid], new.get(iid)
        if not any(row[0] in (r[0], _recipient(r[0])) for r in (before, after) if r):
            raise ValueError(f"Unresolved recipient at Messages!A{n + 1} ({iid})")
        previous = before[1][1:]  # remove the one marker added by initial_rows
        pending = any(v not in ("", None) for v in row[2:4])
        if after is None:
            if row[1] != previous or pending:
                raise ValueError(f"Cannot remove Messages row {n + 1} ({iid}) with unmerged input")
            deleted.append(n)
            continue

        start = n + 1 - len(deleted)
        if before[:2] == after[:2]:
            # A refresh elsewhere must neither overwrite B nor adopt it as the baseline.
            continue
        wanted = after[1][1:]
        if row[1] not in (previous, wanted):
            raise ValueError(f"Unresolved message edit at Messages!B{n + 1} ({iid})")
        # A verified manual rewrite can replace the last committed body. The
        # recipient and any still-uncommitted edits remain protected.
        if pending and (before[0] != after[0] or (row[1] != wanted and iid not in rewrites)):
            raise ValueError(f"Cannot change Messages row {n + 1} ({iid}) with pending controls")
        if before[0] != after[0] and row[0] != after[0]:
            requests.append(_write(n, 0, [[after[0]]]))
        if row[1] != wanted:
            requests.append(_write(n, 1, [[after[1]]]))
        if not deleted:
            requests.append(_resize(n, n + 1))

    # Delete from the bottom. Shift only the six managed columns, retaining
    # grid capacity and keeping each surviving action with its original ID.
    for n in reversed(deleted):
        requests.append({"deleteRange": {"range": sheet.grid(SID, n, n + 1, 0, 6), "shiftDimension": "ROWS"}})
    added = [row for iid, row in new.items() if iid not in rows]
    end = start + len(added)
    if end > CAPACITY:
        raise ValueError("Messages needs more rows")
    if added:
        requests.append(_write(start, 0, [r[:2] for r in added]))
        requests.append(_write(start, 4, [r[4:] for r in added]))
    # Cell shifts don't move row heights. Resize only moved and appended rows.
    first_changed = min(start, deleted[0]) if deleted else start
    if first_changed < end:
        requests.append(_resize(first_changed, end))
    return requests


def main(path):
    out = HERE / "message_plan.json"
    out.unlink(missing_ok=True)  # never leave an older plan available after a conflict
    live = json.loads(Path(path).read_text())
    old = json.loads((HERE / "sheet_live.json").read_text())["Loops"]
    new = json.loads((HERE / "sheet_rows.json").read_text())["Loops"]
    requests = plan(live, old, new)
    out.write_text(json.dumps(requests, ensure_ascii=False, separators=(",", ":")))
    print(f"{out.name}: {len(requests)} requests")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python3 message_rows.py <live_messages.json>")
    try:
        main(sys.argv[1])
    except (ValueError, KeyError, OSError) as exc:
        sys.exit(f"STOP: {exc}")
