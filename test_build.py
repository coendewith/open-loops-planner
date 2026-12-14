"""Public fixtures and temporary files only. Run with python3 -m unittest test_build."""
import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import build


def example():
    return json.loads((build.HERE / "loops.example.json").read_text(encoding="utf-8"))


class StateTests(unittest.TestCase):
    def test_new_planner_is_empty_and_independent(self):
        state = build.empty_state()
        self.assertEqual(build.validate(state), [])
        self.assertIsNone(state["meta"]["swept_at"])
        self.assertIsNone(state["meta"]["previous_sweep"])
        self.assertEqual(state["sections"][0]["id"], "work")
        self.assertEqual(state["items"], [])
        state["items"].append({})
        self.assertEqual(build.empty_state()["items"], [])

    def test_example_and_minimal_task(self):
        data = example()
        self.assertEqual(build.validate(data), [])
        self.assertIn("\n\n", data["items"][1]["outputs"][0]["text"])
        task = {"id": "review", "title": "Review", "detail": "Check the plan",
                "project": "ops", "status": "blocked", "q": 2, "est": 10}
        self.assertEqual(build.validate({"projects": {"ops": "Ops"}, "items": [task]}), [])

    def test_related_fixtures(self):
        data = example()
        actions = json.loads((build.HERE / "meeting_actions.example.json").read_text(encoding="utf-8"))
        tasks = {item["id"]: item for item in data["items"]}
        self.assertTrue(any(item["status"] == "done" for item in tasks.values()))
        self.assertTrue(any(m.get("key") for m in data["milestones"]))
        mine, theirs = actions
        self.assertEqual(mine["owner"], "Me")
        self.assertEqual(mine["action"], tasks[mine["loop_id"]]["title"])
        self.assertEqual(theirs["loop_id"], "")
        self.assertEqual(theirs["owner"], data["waiting"][0]["who"])

    def test_bad_metadata_dates_ids_and_task_values(self):
        data = example()
        data["items"][1]["id"] = data["items"][0]["id"]
        self.assertIn("items[1].id", " ".join(build.validate(data)))
        for key, value in (("id", "invalid id"), ("q", True),
                           ("est", 0), ("due", "2030-02-29"), ("section", "unknown"),
                           ("title", " "), ("at", "2030-04-08T26:00"), ("project", "missing")):
            with self.subTest(key=key):
                data = example()
                data["items"][0][key] = value
                self.assertIn("items[0]." + key, " ".join(build.validate(data)))
        for key, value in (("timezone", "not-a-zone"), ("swept_at", "today")):
            data = build.empty_state()
            data["meta"][key] = value
            self.assertTrue(build.validate(data))

    def test_invalid_messages_and_links(self):
        for key, value in (("head", None), ("text", "  "), ("text", ["body"]),
                           ("link", "file:///example"), ("link", "https://"),
                           ("link", "https://example.org/bad path")):
            with self.subTest(key=key):
                data = example()
                data["items"][1]["outputs"][0][key] = value
                self.assertIn("outputs[0]." + key, " ".join(build.validate(data)))

    def test_other_tabs_and_malformed_input(self):
        for key, field, value in (("parts", "ids", ["unknown"]), ("parts", "stage", "new"),
                                  ("meetings", "role", "new"), ("meetings", "ids", [None]),
                                  ("milestones", "key", "true"), ("milestones", "done", "false"),
                                  ("waiting", "since", None), ("milestones", "date", "2030-04-31")):
            data = example()
            data[key][0][field] = value
            self.assertIn(f"{key}[0].{field}", " ".join(build.validate(data)))
        for data in (None, {}, {"items": None}, {"items": [None]}, {"items": [{"id": []}]}):
            self.assertTrue(build.validate(data))

    def test_two_day_urgency_is_calculated(self):
        today = datetime.date(2030, 4, 8)
        for q, due, expected in ((2, "2030-04-10", 1), (2, "2030-04-11", 2),
                                 (4, "2030-04-07", 3), (3, None, 3)):
            item = {"q": q, "due": due}
            self.assertEqual(build.quadrant(item, today), expected)
            self.assertEqual(item["q"], q)

    def test_cli_validates_only(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            shutil.copy(build.__file__, folder)
            path = folder / "loops.json"
            for data, code in ((example(), 0), (build.empty_state(), 0), ({"items": [{}]}, 1)):
                path.write_text(json.dumps(data), encoding="utf-8")
                result = subprocess.run([sys.executable, "-B", "build.py"], cwd=folder,
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(json.loads(path.read_text(encoding="utf-8")), data)
                self.assertEqual({p.name for p in folder.iterdir()}, {"build.py", "loops.json"})


if __name__ == "__main__":
    unittest.main()
