#!/usr/bin/env python3
"""Check the local planner before rendering a sheet. No network or file writes."""
import datetime
import json
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

HERE = Path(__file__).resolve().parent
ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
DRAFT = re.compile(r"gmail:[\w-]+|(?:slack|file):\S+#\d+")
STATUSES = ("open", "blocked", "done", "dropped")
TYPES = ("reply", "action", "decision", "prep", "waiting", "deadline", "rsvp", "fyi")
STAGES = ("To do", "Drafting", "In review", "Rework", "Waiting", "Ready", "Done")
ROLES = ("active", "listen", "skip")


def empty_state():
    """Each planner starts with an independent, empty set of local records."""
    return {
        "meta": {"swept_at": None, "previous_sweep": None, "timezone": "Europe/Amsterdam"},
        "projects": {"ops": "Operations", "other": "Other"},
        "sections": [{"id": "work", "title": "Work"}],
        "items": [], "waiting": [], "parts": [], "milestones": [],
        "meetings": [], "meeting_roles": {},
    }


def quadrant(item, today):
    """Raise urgency within two days of the due date. Leave the stored priority alone."""
    q = item["q"]
    cutoff = (today + datetime.timedelta(days=2)).isoformat()
    return q - 1 if q in (2, 4) and item.get("due") and item["due"] <= cutoff else q


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _date(value):
    try:
        return datetime.date.fromisoformat(value).isoformat() == value
    except (TypeError, ValueError):
        return False


def _timestamp(value):
    try:
        return datetime.datetime.fromisoformat(value).isoformat(timespec="minutes") == value and len(value) == 16
    except (TypeError, ValueError):
        return False


def _link(value):
    if not _text(value) or re.search(r'[\s"\\]', value):
        return False
    try:
        url = urlsplit(value)
        return url.scheme in ("https", "http") and bool(url.hostname) and url.username is None
    except ValueError:
        return False


def validate(data):
    """List invalid fields without printing message bodies or source content."""
    if not isinstance(data, dict):
        return ["Expected a JSON object"]
    errors = []

    def mapping(key):
        value = data.get(key, {})
        if isinstance(value, dict):
            return value
        errors.append(f"{key} must be an object")
        return {}

    def array(obj, key, prefix=""):
        value = obj.get(key, [])
        if isinstance(value, list):
            return value
        errors.append(f"{prefix}{key} must be an array")
        return []

    def records(key, obj=data, prefix=""):
        for n, value in enumerate(array(obj, key, prefix)):
            path = f"{prefix}{key}[{n}]"
            if isinstance(value, dict):
                yield path, value
            else:
                errors.append(f"{path} must be an object")

    def fields(path, obj, required=(), optional=(), dates=(), urls=("url",)):
        for key in required:
            if not _text(obj.get(key)):
                errors.append(f"{path}.{key} needs text")
        for key in optional:
            if obj.get(key) is not None and not isinstance(obj[key], str):
                errors.append(f"{path}.{key} must be text")
        for key in dates:
            if obj.get(key) is not None and not _date(obj[key]):
                errors.append(f"{path}.{key} needs a YYYY-MM-DD date")
        for key in urls:
            if obj.get(key) not in (None, "") and not _link(obj[key]):
                errors.append(f"{path}.{key} needs an HTTP or HTTPS link")

    def unique_id(path, obj, seen):
        key = obj.get("id")
        if not _text(key) or not ID.fullmatch(key) or key in seen or _date(key):
            errors.append(f"{path}.id needs a unique lowercase slug")
        else:
            seen.add(key)

    meta = mapping("meta")
    fields("meta", meta, dates=("swept_at", "previous_sweep"))
    if "timezone" in meta:
        try:
            ZoneInfo(meta["timezone"])
        except (ValueError, TypeError, ZoneInfoNotFoundError):
            errors.append("meta.timezone needs a valid IANA time zone")
    if "sheet" in meta:
        if isinstance(meta["sheet"], dict):
            fields("meta.sheet", meta["sheet"])
        else:
            errors.append("meta.sheet must be an object")

    projects = mapping("projects")
    for key, name in projects.items():
        if not ID.fullmatch(key) or _date(key) or not _text(name) or name.startswith("="):
            errors.append("Each project needs a lowercase slug and a plain text name")
    sections = set()
    for path, section in records("sections"):
        unique_id(path, section, sections)

    if "items" not in data:
        errors.append("items is required. Use [] for an empty planner")
    seen = set()
    for path, item in records("items"):
        unique_id(path, item, seen)
        fields(path, item, ("title", "detail", "project"), ("note", "src", "closed_note"),
               ("due", "since", "closed", "agenda_date"))
        if item.get("status") not in STATUSES:
            errors.append(f"{path}.status must be one of {STATUSES}")
        if item.get("type") is not None and item["type"] not in TYPES:
            errors.append(f"{path}.type must be one of {TYPES}")
        if item.get("sev") not in (None, "now", "day", "wk", "idle"):
            errors.append(f"{path}.sev must be now, day, wk or idle")
        if not _text(item.get("project")) or item["project"] not in projects:
            errors.append(f"{path}.project must match a project key")
        if item.get("section") is not None and (
                not _text(item["section"]) or item["section"] not in sections):
            errors.append(f"{path}.section must match a section id")
        if item.get("status") in ("open", "blocked"):
            if type(item.get("q")) is not int or item["q"] not in range(1, 5):
                errors.append(f"{path}.q needs an integer from 1 to 4")
            if type(item.get("est")) is not int or item["est"] <= 0:
                errors.append(f"{path}.est needs a positive number of minutes")
        elif item.get("closed") is None:
            errors.append(f"{path}.closed needs the date the task was closed")
        if item.get("at") is not None and not _timestamp(item["at"]):
            errors.append(f"{path}.at needs a local YYYY-MM-DDTHH:MM time")
        if item.get("at") and item.get("agenda_date"):
            errors.append(f"{path} can have either at or agenda_date")
        if (item.get("at") or item.get("agenda_date")) and (item.get("outputs") or item.get("drafts")):
            errors.append(f"{path} needs a separate task for the message")
        for ref in array(item, "drafts", f"{path}."):
            if not _text(ref) or not DRAFT.fullmatch(ref):
                errors.append(f"{path}.drafts needs gmail:ID, slack:PATH#N or file:PATH#N references")
        for opath, output in records("outputs", item, f"{path}."):
            fields(opath, output, ("head", "text"), ("note", "ref"), urls=("link",))

    for path, record in records("waiting"):
        fields(path, record, ("who", "what", "since"), ("src",), ("since",))
    for path, record in records("milestones"):
        fields(path, record, ("date", "label"), dates=("date",))
        for flag in ("key", "done"):
            if flag in record and not isinstance(record[flag], bool):
                errors.append(f"{path}.{flag} must be true or false")
        if record.get("project") is not None and (
                not _text(record["project"]) or record["project"] not in projects):
            errors.append(f"{path}.project must match a project key")

    def check_refs(path, record):
        for ref in array(record, "ids", f"{path}."):
            if not _text(ref) or ref not in seen:
                errors.append(f"{path}.ids contains an unknown task id")

    for path, part in records("parts"):
        fields(path, part, ("part", "next"), ("owner", "src"), ("due",))
        if not _text(part.get("project")) or part["project"] not in projects:
            errors.append(f"{path}.project must match a project key")
        if part.get("stage") not in STAGES:
            errors.append(f"{path}.stage must be one of {STAGES}")
        check_refs(path, part)
    meetings = set()
    for path, meeting in records("meetings"):
        unique_id(path, meeting, meetings)
        fields(path, meeting, ("title",), ("with", "note", "kind", "end"), urls=("url", "brief"))
        if not _timestamp(meeting.get("start")):
            errors.append(f"{path}.start needs a local YYYY-MM-DDTHH:MM time")
        if meeting.get("role") not in ROLES:
            errors.append(f"{path}.role must be one of {ROLES}")
        check_refs(path, meeting)
    for entry in mapping("meeting_roles").values():
        if not isinstance(entry, dict) or entry.get("role") not in ROLES:
            errors.append(f"Each meeting_roles entry needs a role from {ROLES}")
    return errors


def main():
    try:
        data = json.loads((HERE / "loops.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        sys.exit(f"Could not read loops.json. {exc}")
    errors = validate(data)
    if errors:
        sys.exit("Check loops.json\n- " + "\n- ".join(errors))
    live = [i for i in data["items"] if i["status"] in ("open", "blocked")]
    drafts = sum(len(i.get("outputs", [])) for i in live)
    print(f"Validated {len(live)} open tasks and {drafts} editable messages.")


if __name__ == "__main__":
    main()
