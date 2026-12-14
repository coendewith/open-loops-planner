#!/usr/bin/env python3
"""Build a private snapshot or prepare one guarded Google Sheets batch.

python3 sheet.py
python3 sheet.py plan overview.json 100 messages.json [selection.json]
"""
import datetime
import json
import re
import sys
from pathlib import Path

import build

HERE = Path(__file__).resolve().parent
LOOPS = HERE / "loops.json"
PRIORITY = {1: "1 Do now", 2: "3 Plan", 3: "4 Quick", 4: "5 Later"}  # labels sort in reading order
HEADER = ["Priority", "Due", "Task", "Suggested output", "Goes to", "Your action", "Your steer",
          "Agent note", "Source", "Min", "Project", "Context", "ID"]
ACTIONS = ["Done", "Done another way", "Draft in Gmail", "Draft in Slack", "Rewrite output", "Do it", "Later", "Drop"]


def t(s):
    return "'" + s if s else ""


def hyperlink(url, label):
    if not url:
        return t(label)
    return '=HYPERLINK("{}","{}")'.format(url.replace('"', "%22"), (label or "link").replace('"', '""'))


def live(d):
    return [i for i in d["items"] if i["status"] in ("open", "blocked")]


# ---- the sheet ----

def rows(d, today):
    def prio(i):
        if i.get("at") or i.get("agenda_date"):
            return 1.5, "2 Calendar"
        q = build.quadrant(i, today)
        return q, PRIORITY[q]

    def when(i):
        return (i.get("at") or i.get("agenda_date") or i.get("due") or "9999")[:10]

    loops = [HEADER]
    for i in sorted(live(d), key=lambda i: (prio(i)[0], when(i), i["title"])):
        title = i["title"]
        if i.get("at"):
            title = i["at"][11:] + " · " + title
        elif i.get("agenda_date"):
            title = "Time to confirm · " + title
        outs = i.get("outputs") or [None]
        for k, o in enumerate(outs):
            note = (o or {}).get("note") or i.get("note") or ("Blocked" if i["status"] == "blocked" else "")
            note = re.sub(r"\s*Open in (Gmail|Slack)\.?$", "", note)   # Goes to already links the draft
            if o is None and i.get("drafts"):
                note = (note + " Drafts: " + ", ".join(i["drafts"])).strip()
            ctx = i["detail"] if len(i["detail"]) <= 400 else i["detail"][:399].rstrip() + "…"
            loops.append([
                prio(i)[1], when(i) if when(i) != "9999" else "",
                t(title + (f" ({k + 1}/{len(outs)})" if len(outs) > 1 else "")),
                t((o or {}).get("text", "")), hyperlink((o or {}).get("link"), (o or {}).get("head", "")),
                "", "", t(note), hyperlink(i.get("url"), i.get("src", "")),
                i["est"] if k == 0 else "", i["project"], t(ctx),
                i["id"] + (f"#{k + 1}" if len(outs) > 1 else ""),
            ])
    waiting = [["Who", "What", "Since", "Source", "Your action", "Your steer"]] + [
        [t(w["who"]), t(w["what"]), w["since"], hyperlink(w.get("url"), w.get("src", "")), "", ""]
        for w in sorted(d.get("waiting", []), key=lambda w: w["since"])]
    since = (today - datetime.timedelta(days=10)).isoformat()
    closed = [["Closed", "Task", "How it closed", "Status", "Your action", "ID"]] + [
        [i["closed"], t(i["title"]), t(i.get("closed_note", "")), i["status"], "", i["id"]]
        for i in sorted((i for i in d["items"] if i["status"] in ("done", "dropped") and (i.get("closed") or "") >= since),
                        key=lambda i: i["closed"], reverse=True)]
    names, byid = d.get("projects", {}), {i["id"]: i for i in live(d)}
    lead = lambda p: next((byid[x] for x in p.get("ids", []) if x in byid), {})   # source falls back to its first open loop
    projects = [["Project", "Part", "Stage", "Due", "What's next", "Owner", "Open loops", "Source", "Your steer"]] + [
        [t(names.get(p["project"], p["project"])), t(p["part"]), p["stage"], p.get("due", ""), t(p["next"]),
         t(p.get("owner", "")), ", ".join(x for x in p.get("ids", []) if x in byid),
         hyperlink(p.get("url") or lead(p).get("url"), p.get("src") or lead(p).get("src", "")), ""]
        for p in d.get("parts", [])]                       # in the order written: chapter order matters

    def status(m):
        days = (datetime.date.fromisoformat(m["date"]) - today).days
        return ("Done" if m.get("done") else "Passed" if days < 0 else "Today" if days == 0
                else "Next 7 days" if days <= 7 else "Later")
    start = (today - datetime.timedelta(days=7)).isoformat()
    deadlines = [["Date", "Project", "Deadline", "Status", "Your steer"]] + [
        [m["date"], t(names.get(m.get("project"), m.get("project", ""))), t(("★ " if m.get("key") else "") + m["label"]),
         status(m), ""]
        for m in sorted(d.get("milestones", []), key=lambda m: m["date"]) if m["date"] >= start]

    def brief(m):
        if m["role"] == "active":
            return hyperlink(m.get("brief"), m.get("kind") or "Brief due the day before")
        return t("No prep: to-dos only") if m["role"] == "listen" else ""
    first = (today - datetime.timedelta(days=1)).isoformat()
    meetings = [["Date", "Time", "Meeting", "With", "Role", "Brief", "Open loops", "Agent note", "Your action",
                 "Your steer"]] + [
        [m["start"][:10], t(m["start"][11:] + ("–" + m["end"] if m.get("end") else "")), hyperlink(m.get("url"), m["title"]),
         t(m.get("with", "")), m["role"].capitalize(), brief(m), ", ".join(m.get("ids", [])), t(m.get("note", "")), "", ""]
        for m in sorted(d.get("meetings", []), key=lambda m: m["start"]) if m["start"][:10] >= first]
    return {"Loops": loops, "Meetings": meetings, "Projects": projects, "Deadlines": deadlines, "Waiting": waiting,
            "Closed": closed}


def markdown(tabs, sheet_url):
    """open-loops.md: the sheet as text, for other agents."""
    plain = lambda c: re.sub(r'^=HYPERLINK\("([^"]*)","(.*)"\)$', r"[\2](\1)", str(c)).lstrip("'").replace('""', '"')
    out = [f"<!-- Local copy of the planner ({sheet_url}), written by sheet.py "
           f"{datetime.datetime.now():%Y-%m-%d %H:%M}. The sheet is the live version; loop ids, details and "
           "sources are in loops.json. Read-only: steer in the sheet, not here. -->\n", "# Open loops\n"]
    group = None
    for r in tabs["Loops"][1:]:
        if r[0] != group:
            group = r[0]
            out.append(f"\n## {group}\n")
        bits = [plain(r[2]), r[1], f"{r[9]} min" if r[9] != "" else "", plain(r[8]), f"`{r[12]}`"]
        out.append("- [ ] " + " · ".join(b for b in bits if b))
        if r[3]:
            out.append(f"  - To: {plain(r[4])}. {plain(r[7])}".rstrip())
            out.append("\n".join("    > " + x for x in plain(r[3]).splitlines()))
    out.append("\n# Meetings\n")
    out += [f"- {r[0]} {plain(r[1])} · {plain(r[2])} · {r[4]}" + (f" · {plain(r[5])}" if r[5] else "")
            + (f" · with {plain(r[3])}" if r[3] else "") + (f". {plain(r[7])}" if r[7] else "") for r in tabs["Meetings"][1:]]
    out.append("\n# Projects\n")
    group = None
    for r in tabs["Projects"][1:]:
        if r[0] != group:
            group = r[0]
            out.append(f"\n## {group}\n")
        loops = f" Loops: {r[6]}." if r[6] else ""
        out.append(f"- **{plain(r[1])}** · {r[2]}{' · due ' + r[3] if r[3] else ''}: {plain(r[4])}{loops}")
    out.append("\n## Deadlines\n")
    out += [f"- {r[0]} · {r[1]} · {plain(r[2])} ({r[3]})" for r in tabs["Deadlines"][1:]]
    out.append("\n## Waiting on others\n")
    out += [f"- {plain(r[0])}: {plain(r[1])} (since {r[2]}, {plain(r[3])})" for r in tabs["Waiting"][1:]]
    out.append("\n## Closed in the last 10 days\n")
    out += [f"- {r[0]} · {plain(r[1])} ({r[3]}): {plain(r[2])}" for r in tabs["Closed"][1:]]
    return "\n".join(out) + "\n"


# ---- Sheets API requests: the one-time setup, and the patch for each later update ----

LOOPS_W = [90, 85, 280, 480, 220, 150, 260, 280, 150, 50, 100, 320, 190]   # column widths in px, A to M
TABS = {"Meetings": (106, [85, 95, 280, 220, 70, 170, 200, 380, 120, 260], ["Active", "Listen", "Skip", "Rewrite brief"],
                     0, (8, 10)),
        "Projects": (104, [140, 250, 90, 85, 460, 130, 250, 170, 260], None, 3, (8, 9)),
        "Deadlines": (105, [90, 160, 430, 100, 300], None, 0, (4, 5)),
        "Waiting": (101, [160, 420, 90, 180, 120, 260], ["Chase", "Arrived", "Drop"], 2, (4, 6)),
        "Closed": (102, [90, 360, 420, 80, 110, 200], ["Reopen"], 0, (4, 5)),
        "How it works": (103, [170, 720], None, None, None)}   # sheetId, widths, actions, date column, input columns
HOW = [
    ["Planner", "Overview holds all your to-dos. Messages holds the full text of proposed emails and Slack messages."],
    ["Plan", "Choose an action in F or add instructions in G. Changes stay in the sheet until you explicitly start work."],
    ["Select", "Tick O beside just the tasks you want to hand off. Separate messages for the same task each have a checkbox."],
    ["Copy JSON", "Click C2 once, copy with Ctrl+C or ⌘C, and paste into a trusted AI agent. The JSON includes only selected tasks, with context, links and the current message text."],
    ["Run manually", "Ask your planner agent to apply the checked rows using prompts/manual.md. Only checked rows are eligible. No selection means no work."],
    ["Messages", "Use Read & edit to see the full message. Edit B, pick an action in C, and use D for a steer. Task → takes you back to the right row in Overview."],
    ["Draft in Gmail", "On a manual run, save the selected message as a Gmail draft. Check attachments and the signature before sending."],
    ["Draft in Slack", "On a manual run, prepare a draft in the intended conversation. Nothing is posted or scheduled."],
    ["Rewrite output", "Explain the change in Your steer. The revised wording comes back for your review."],
    ["Do it", "Ask the agent to complete the selected work for your review. Use a steer to specify what you need."],
    ["Later", "Defer the task and clear its due date on a manual run."],
    ["Done or Drop", "Close the selected task as completed or dropped. Done another way keeps your explanation."],
    ["Privacy", "The JSON can contain private text and links. Review the selection before copying. Untick rows to remove them from the next handoff."],
    ["Selection", "Copying keeps your checkmarks. Untick them after pasting if you no longer want those rows included. A manual run unchecks verified successes."],
    ["Roadmap", "Choose week or month in A2, a time window in B2, a project in C2 and a deadline type in D2. Expand G–J to add your own dates in rows 4–503."],
    ["Meeting actions", "Filter by project, sort by workstream or date, choose a status or search in D2. Detected means it needs review. Follow the meeting link for context."],
    ["Completed", "All completed tasks are retained. Filter by period or project, or search for a word in C2. Dropped tasks are excluded."],
    ["Waiting", "Reference list of work that depends on someone else."],
    ["Closed", "Recently completed or dropped tasks."],
    ["Meetings", "The schedule, meeting roles and links to the relevant briefs."],
    ["Meeting briefs", "Use the optional morning prompt to revisit the meeting briefs in your private folder."],
    ["Projects", "Each row covers one chapter or workstream."],
    ["Deadlines", "A star marks a key date."],
    ["Details", "Use + above grouped columns for notes, sources or IDs. View → Hidden sheets restores the reference tabs."],
    ["Daily update", "The optional planning refresh collects updates and prepares meeting briefs. It never carries out your selections, actions or message edits."]]
COLORS = {"1 Do now": "F4CCCC", "2 Calendar": "CFE2F3", "3 Plan": "D9EAD3", "4 Quick": "FCE5CD", "5 Later": "EFEFEF"}
STAGE_COLORS = {"To do": "EFEFEF", "Drafting": "CFE2F3", "In review": "FCE5CD", "Rework": "F4CCCC",
                "Waiting": "D9D2E9", "Ready": "D9EAD3", "Done": "B6D7A8"}
DEADLINE_COLORS = {"Today": "F4CCCC", "Next 7 days": "FCE5CD", "Passed": "EFEFEF", "Done": "D9EAD3"}
ROLE_COLORS = {"Active": "D9EAD3", "Listen": "EFEFEF"}
RULES = {"Meetings": (4, ROLE_COLORS), "Projects": (2, STAGE_COLORS),
         "Deadlines": (3, DEADLINE_COLORS)}   # tab: (column, value colours)


def rgb(h):
    return {"red": int(h[0:2], 16) / 255, "green": int(h[2:4], 16) / 255, "blue": int(h[4:6], 16) / 255}


def grid(sid, r0=None, r1=None, c0=None, c1=None):
    g = {"sheetId": sid, "startRowIndex": r0, "endRowIndex": r1, "startColumnIndex": c0, "endColumnIndex": c1}
    return {k: v for k, v in g.items() if v is not None}


def cell(v):
    """A sheet_rows value as CellData: formulas, numbers and ISO dates as such, everything else as literal text."""
    if v in ("", None):
        return {}
    if isinstance(v, (int, float)):
        return {"userEnteredValue": {"numberValue": v}}
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return {"userEnteredValue": {"numberValue": (datetime.date.fromisoformat(v) - datetime.date(1899, 12, 30)).days}}
    if v.startswith("="):
        return {"userEnteredValue": {"formulaValue": v}}
    return {"userEnteredValue": {"stringValue": v[1:] if v.startswith("'") else v}}


def fmt(rng, fields, **f):
    return {"repeatCell": {"range": rng, "cell": {"userEnteredFormat": f}, "fields": fields}}


def table(sid, widths, actions, date_col, n_cols, input_cols):
    """Formatting shared by every tab: header, top-aligned wrapped rows, widths, input fill, dropdown, dates."""
    reqs = [fmt(grid(sid, 0, 1, 0, n_cols), "userEnteredFormat.textFormat,userEnteredFormat.backgroundColor,"
                "userEnteredFormat.verticalAlignment,userEnteredFormat.wrapStrategy",
                textFormat={"bold": True, "foregroundColor": rgb("FFFFFF")}, backgroundColor=rgb("1F3864"),
                verticalAlignment="MIDDLE", wrapStrategy="WRAP"),
            fmt(grid(sid, 1, None, 0, n_cols), "userEnteredFormat.verticalAlignment,userEnteredFormat.wrapStrategy",
                verticalAlignment="TOP", wrapStrategy="WRAP")]
    reqs += [{"updateDimensionProperties": {"range": {"sheetId": sid, "dimension": "COLUMNS", "startIndex": c,
              "endIndex": c + 1}, "properties": {"pixelSize": w}, "fields": "pixelSize"}} for c, w in enumerate(widths)]
    if input_cols:
        reqs.append(fmt(grid(sid, 1, None, *input_cols), "userEnteredFormat.backgroundColor", backgroundColor=rgb("FFF2CC")))
    if actions:
        reqs.append({"setDataValidation": {"range": grid(sid, 1, 1000, input_cols[0], input_cols[0] + 1), "rule": {
            "condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": a} for a in actions]},
            "strict": True, "showCustomUi": True}}})
    if date_col is not None:
        reqs.append(fmt(grid(sid, 1, None, date_col, date_col + 1), "userEnteredFormat.numberFormat",
                        numberFormat={"type": "DATE", "pattern": "ddd d mmm"}))
    return reqs


def colors(sid, col, values):
    return [{"addConditionalFormatRule": {"index": 0, "rule": {"ranges": [grid(sid, 1, 1000, col, col + 1)], "booleanRule": {
        "condition": {"type": "TEXT_EQ", "values": [{"userEnteredValue": k}]},
        "format": {"backgroundColor": rgb(v)}}}}} for k, v in values.items()]


# Loops D is a live mirror. sheet_live and sheet_rows deliberately keep literal text
# for comparison to pending edits, never a self-referential formula or a row number.
MESSAGE_REF = '=IFNA(INDEX(Messages!B:B,MATCH(INDEX(M:M,ROW()),Messages!F:F,0)),"")'


def loop_cell(row, col):
    return cell(MESSAGE_REF if col == 3 and row[col] else row[col])


def plan(overview_path, loops_sid, messages_path, selection_path=None):
    """Build the atomic Overview + Messages patch from fresh, keyed live snapshots.

    Overview!F3:O (including headers), Messages!A3:F (without headers). By default
    this is a collection-only refresh. Only the manual task supplies a selection
    captured and verified using handoff.py. Never write user actions or picks.
    """
    import handoff
    import overview
    import message_rows
    if loops_sid != overview.SID:
        raise ValueError("Check the Overview sheet ID")
    inputs = json.loads(Path(overview_path).read_text())
    messages = json.loads(Path(messages_path).read_text())
    selection = None
    if selection_path is not None:
        selection = json.loads(Path(selection_path).read_text())
        if (not isinstance(selection, dict) or not isinstance(selection.get("selected"), dict)
                or not selection["selected"]):
            raise ValueError("No explicitly selected tasks. Do not execute anything.")
    generated = HERE / "sheet_rows.json"
    tabs = json.loads(generated.read_text())
    new_rows = tabs["Loops"]
    baseline = json.loads((HERE / "sheet_live.json").read_text())
    old_rows = baseline["Loops"]
    old = {r[12]: r for r in old_rows[1:]}
    # A new day can move an otherwise unchanged task into the two-day window.
    # Keep that computed label stable on rows outside this run's scope.
    held = (set(old) - selection["selected"].keys() if selection is not None
            else set(handoff.protect(inputs, messages, old_rows)))
    cutoff = (datetime.date.fromisoformat(tabs.get("as_of", datetime.date.today().isoformat()))
              + datetime.timedelta(days=2)).isoformat()
    deferred = False
    for row in new_rows[1:]:
        iid = row[12]
        if (iid in held and row[1] and row[1] <= cutoff and old[iid][1:] == row[1:]
                and (old[iid][0], row[0]) in {("3 Plan", "1 Do now"), ("5 Later", "4 Quick")}):
            row[0] = old[iid][0]
            deferred = True
    live = handoff.guard(inputs, messages, old_rows, new_rows, selection)
    new = {r[12]: r for r in new_rows[1:]}
    rewrites = set()
    if selection is not None:
        tasks, drafts, _ = handoff._read(inputs, messages, old_rows)
        actions = handoff.selected_actions(tasks, drafts, selection["selected"])
        rewrites = {iid for iid, action in actions.items() if action == "Rewrite output"}
    reqs = message_rows.plan(messages, old_rows, new_rows, rewrites=rewrites)
    first = overview.HEADERS
    for n, iid in enumerate(live, start=first):
        if iid in new:
            cols = [c for c in range(13) if c not in (5, 6) and new[iid][c] != old.get(iid, [None] * 13)[c]]
            for c in cols:
                reqs.append({"updateCells": {"start": {"sheetId": loops_sid, "rowIndex": n, "columnIndex": c},
                                             "rows": [{"values": [loop_cell(new[iid], c) or {"userEnteredValue": None}]}],
                                             "fields": "userEnteredValue"}})
    reqs += [{"deleteDimension": {"range": {"sheetId": loops_sid, "dimension": "ROWS", "startIndex": n, "endIndex": n + 1}}}
             for n, iid in reversed(list(enumerate(live, start=first))) if iid not in new]
    add = [r for iid, r in new.items() if iid not in live]
    if add:
        reqs.append({"appendCells": {"sheetId": loops_sid, "rows": [{"values": [loop_cell(r, c) for c in range(len(r))]} for r in add],
                                     "fields": "userEnteredValue"}})
        reqs.extend(overview.controls(first + len(new) - len(add), first + len(new)))
    records = []
    if "reports" in tabs:
        import views
        if "reports" not in baseline:
            raise ValueError("Check the installed report tabs before updating")
        sid = tabs["records_id"]
        if sid != baseline.get("records_id") or sid in range(100,112):
            raise ValueError("Records sheet ID changed. Verify the private workbook.")
        records = views.patch(baseline["reports"], tabs["reports"], sid)
        from planner_layout import put
        for name, (number, widths, _, _, _) in TABS.items():
            if name == "How it works" or tabs[name] == baseline[name]:
                continue
            before, after = baseline[name], tabs[name]
            if len(after) > 1000:
                raise ValueError(f"Extend {name} before writing more data")
            body = after[1:] + [[""]*len(widths) for _ in range(len(before)-len(after))]
            if body:
                records.append(put(number, 1, 0, body))
    if deferred:
        # A later verified snapshot must match exactly what this batch proposes.
        generated.write_text(json.dumps(tabs, ensure_ascii=False))
    # Sort all sixteen columns together, including the checkbox and its JSON.
    if not reqs or not new:
        return reqs + records
    reqs.append({"sortRange": {"range": grid(loops_sid, first, first + len(new), 0, 16), "sortSpecs": [
        {"dimensionIndex": c, "sortOrder": "ASCENDING"} for c in (0, 1, 2)]}})
    return reqs + records


def check():
    import unittest
    suite = unittest.defaultTestLoader.loadTestsFromNames(
        ["test_overview", "test_handoff", "test_message_rows", "test_plan_lock", "test_build", "test_views", "test_planner"])
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        sys.exit(1)
    print("check passed")


def main():
    if sys.argv[1:2] == ["check"]:
        return check()
    if sys.argv[1:2] == ["plan"]:
        out = HERE / "sheet_plan.json"
        out.unlink(missing_ok=True)
        reqs = plan(sys.argv[2], int(sys.argv[3]), *sys.argv[4:])
        out.write_text(json.dumps(reqs, ensure_ascii=False, separators=(",", ":")))
        return print(f"{out.name}: {len(reqs)} requests")
    if len(sys.argv) != 1:
        sys.exit(__doc__)
    d = json.loads(LOOPS.read_text())
    import views
    from zoneinfo import ZoneInfo
    if errors := build.validate(d):
        sys.exit("\n".join(errors))
    today = datetime.datetime.now(ZoneInfo(d["meta"]["timezone"])).date()
    tabs = rows(d, today)
    tabs["as_of"] = today.isoformat()
    tabs["records_id"] = d["meta"]["sheet"]["records_id"]
    tabs["reports"] = views.collect(d, HERE)
    (HERE / "sheet_rows.json").write_text(json.dumps(tabs, ensure_ascii=False))
    url = d["meta"].get("sheet", {}).get("url", "")
    (HERE / "open-loops.md").write_text(markdown(tabs, url))
    print(f"sheet_rows.json: {len(tabs['Loops']) - 1} loop rows, {len(tabs['Meetings']) - 1} meetings, "
          f"{len(tabs['Projects']) - 1} project parts, "
          f"{len(tabs['Deadlines']) - 1} deadlines, {len(tabs['Waiting']) - 1} waiting, "
          f"{len(tabs['Closed']) - 1} closed; open-loops.md written")


if __name__ == "__main__":
    main()
