#!/usr/bin/env python3
"""Offline installer for a new, empty private Google Sheet. Never contacts a service."""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from zoneinfo import ZoneInfo

import build
import overview
import planner_layout as layout
import sheet
import views

HERE = Path(__file__).resolve().parent
RESERVED = {100, *[v[0] for v in sheet.TABS.values()], 107,108,109,110,111}


def write(path, obj):
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as tmp:
        json.dump(obj,tmp,ensure_ascii=False,indent=2 if path.name=="loops.json" else None)
        tmp.write("\n")
    os.replace(tmp.name,path)


def init(zone):
    ZoneInfo(zone)
    names = ("loops.json","meeting_actions.json","profile.md","sheet_live.json","sheet_rows.json",
             "sheet_setup.json","sheet_plan.json")
    if any((HERE / name).exists() for name in names):
        raise ValueError("This folder already contains planner data. Resume setup or choose a fresh folder.")
    data = build.empty_state()
    data["meta"]["timezone"] = zone
    write(HERE/"loops.json",data)
    write(HERE/"meeting_actions.json",[])
    (HERE/"profile.md").write_text(
        f"# Private planner\n\nTimezone {zone}\n\n## My role and working days\n\n## Approved sources\n"
        "\n## Projects and glossary\n\n## Optional planning schedules\n\nOff\n", encoding="utf-8")
    print("Empty planner initialized. Add your preferences in profile.md.")


def install(tabs,zone):
    """Provision all sheets in one atomic request. Keep the starter sheet as Records."""
    sid=tabs["records_id"]
    req=[{"addSheet":{"properties":{"sheetId":100,"title":"Overview","index":0,
                                     "gridProperties":{"rowCount":1000,"columnCount":16}}}}]
    for name,(number,widths,_,_,_) in sheet.TABS.items():
        req.append({"addSheet":{"properties":{"title":name,"sheetId":number,"hidden":True,
                    "gridProperties":{"rowCount":1000,"columnCount":len(widths)}}}})
    today=layout.create()
    today[0]["addSheet"]["properties"].update(index=1,hidden=True)
    today[1]={"updateSpreadsheetProperties":{"properties":{
        "timeZone":zone,"autoRecalc":"HOUR","locale":"en_GB"},"fields":"timeZone,autoRecalc,locale"}}
    messages=layout.messages()
    req += [today[0], messages[0], today[1]]
    req += [layout.put(100,0,0,[sheet.HEADER])]
    req += sheet.table(100,sheet.LOOPS_W,sheet.ACTIONS,1,13,(5,7))
    req += sheet.colors(100,0,sheet.COLORS) + layout.tab("Loops")
    req += overview.view_setup()
    req += messages[1:] + today[2:] + layout.today_style()
    for name,(number,widths,_,date_col,inputs) in sheet.TABS.items():
        if name != "How it works":
            req += [layout.put(number,0,0,[tabs[name][0]])]
            req += sheet.table(number,widths,None,date_col,len(widths),None)
            if name in sheet.RULES:
                req += sheet.colors(number,*sheet.RULES[name])
        req += layout.tab(name)
        if inputs:
            # Secondary sheets are generated references. No edit controls here.
            req += [layout.dim(number,"COLUMNS",*inputs,hiddenByUser=True)]
    req += views.setup(sid,reuse=True)
    req += views.patch(None,tabs["reports"],sid)
    return req


def setup(book,blank):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{20,128}",book):
        raise ValueError("Use the ID of the new blank Google Sheet")
    if blank in RESERVED or not 0 <= blank < 2**31:
        raise ValueError("Unexpected starter tab ID. Use a new blank spreadsheet.")
    if (HERE/"sheet_live.json").exists():
        raise ValueError("Already installed. Never run setup twice.")
    data=json.loads((HERE/"loops.json").read_text())
    if data["meta"].get("sheet") or (HERE/"sheet_setup.json").exists():
        raise ValueError("A setup is pending. Inspect the target before using the existing batch.")
    if any(data.get(k) for k in ("items","milestones","parts","meetings","waiting")) or json.loads(
            (HERE/"meeting_actions.json").read_text()) != []:
        raise ValueError("Start with an empty planner. Run the first refresh after verifying setup.")
    if errors:=build.validate(data):
        raise ValueError("\n".join(errors))
    zone=data["meta"]["timezone"]
    data["meta"]["sheet"]={"id":book,"records_id":blank,
        "url":f"https://docs.google.com/spreadsheets/d/{book}/edit#gid=100"}
    tabs=sheet.rows(data,datetime.datetime.now(ZoneInfo(zone)).date())
    tabs["records_id"]=blank
    tabs["reports"]=views.reports(data,[])
    requests=install(tabs,zone)
    write(HERE/"sheet_rows.json",tabs)
    write(HERE/"sheet_setup.json",requests)
    write(HERE/"loops.json",data)
    print(f"sheet_setup.json contains {len(requests)} requests. Apply only to the verified blank sheet.")
    print(data["meta"]["sheet"]["url"])


def accept():
    """Advance the local baseline only after the agent has verified the remote batch."""
    live=HERE/"sheet_live.json"
    job=HERE/("sheet_plan.json" if live.exists() else "sheet_setup.json")
    if not job.is_file() or not isinstance(json.loads(job.read_text()),list):
        raise ValueError("No matching batch to accept")
    path=HERE/"sheet_rows.json"
    rows=json.loads(path.read_text())
    data=json.loads((HERE/"loops.json").read_text())
    if rows.get("records_id") != data["meta"]["sheet"]["records_id"] or "reports" not in rows:
        raise ValueError("Planner and snapshot differ")
    if rows["reports"] != views.collect(data,HERE):
        raise ValueError("Planner changed since the batch was built. Reconcile before accepting.")
    if live.exists() and job.stat().st_mtime_ns < path.stat().st_mtime_ns:
        raise ValueError("The snapshot changed. Verify the plan again.")
    write(live,rows)
    job.unlink()
    print("Saved the verified snapshot.")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest="command", required=True)
    new=commands.add_parser("init")
    new.add_argument("--timezone", default="Europe/Amsterdam")
    start=commands.add_parser("setup")
    start.add_argument("spreadsheet_id")
    start.add_argument("blank_tab_id",type=int)
    commands.add_parser("accept")
    options=parser.parse_args()
    if options.command=="init":
        init(options.timezone)
    elif options.command=="setup":
        setup(options.spreadsheet_id,options.blank_tab_id)
    else:
        accept()


if __name__=="__main__":
    os.umask(0o077)
    try:
        main()
    except (OSError,ValueError,KeyError) as error:
        sys.exit(f"Stop. {error}")
