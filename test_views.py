"""Offline checks for the reference views using the public workshop fixtures."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import build
import views

HERE = Path(__file__).resolve().parent


def fixture(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.data = fixture("loops.example.json")
        self.actions = fixture("meeting_actions.example.json")
        self.example = views.reports(self.data, self.actions)
        self.blank = views.reports(build.empty_state(), [])

    def test_blank_and_full_reports(self):
        for key in ("dates", "actions", "done"):
            self.assertEqual(self.blank[key], [])
        self.assertEqual(self.blank["projects"][0], ["All projects"])
        self.assertCountEqual([row[3] for row in self.example["dates"]], ["Major", "Workstream", "Task"])
        self.assertEqual(self.example["done"][0][:3],
                         ["2030-04-08", "'Example workshop", "'Confirm the workshop length"])
        for key, (_, headers) in views.BLOCKS.items():
            for row in self.example[key]:
                self.assertEqual(len(row), len(headers), key)

    def test_deadlines_and_history_are_per_task(self):
        task, reply, completed = self.data["items"]
        task["outputs"] = reply["outputs"] * 2
        self.data["milestones"][0]["done"] = True
        self.data["parts"][0]["stage"] = "Done"
        self.data["items"].append(dict(completed, id="cancelled", status="dropped"))
        report = views.reports(self.data, self.actions)
        self.assertEqual([row[3] for row in report["dates"]], ["Task"])
        self.assertEqual(report["done"], self.example["done"])
        task["agenda_date"] = task["due"]
        self.assertEqual(views.reports(self.data, [])["dates"], [])

    def test_linked_task_status_wins_and_unlinked_owners_stay_distinct(self):
        self.actions[0]["status"] = "Decision"
        for status, expected in (("open", "Open"), ("blocked", "Waiting"),
                                 ("done", "Done"), ("dropped", "Dropped")):
            self.data["items"][0].update(status=status, closed="2030-04-09")
            mine, other = views.reports(self.data, self.actions)["actions"]
            self.assertEqual((mine[2], mine[8]), (expected, "Mine"))
            self.assertEqual((other[2], other[8]), ("Waiting", "Others"))
        self.actions[1].update(owner="", status="")
        other = views.reports(self.data, self.actions)["actions"][1]
        self.assertEqual((other[2], other[8]), ("Detected", "Unassigned"))

    def test_invalid_actions_and_missing_file_stop_the_refresh(self):
        for actions in ([self.actions[0]] * 2, [{"id": "missing-text"}],
                        [dict(self.actions[1], status="Unknown")]):
            with self.assertRaises(ValueError):
                views.reports(self.data, actions)
        with patch.object(Path, "is_file", return_value=False), self.assertRaises(ValueError):
            views.collect(self.data, HERE)
        with patch.object(Path, "is_file", return_value=True), \
                patch.object(Path, "read_text", return_value=json.dumps(self.actions)):
            self.assertEqual(views.collect(self.data, HERE), self.example)

    def test_first_write_and_idempotent_refresh(self):
        requests = views.patch(None, self.example)
        self.assertEqual(len(requests), len(views.BLOCKS))
        for request, (col, labels) in zip(requests, views.BLOCKS.values()):
            op = request["updateCells"]
            self.assertEqual(op["range"]["sheetId"], views.RECORDS)
            self.assertEqual(op["range"]["startColumnIndex"], col)
            self.assertEqual(op["range"]["endColumnIndex"], col + len(labels))
            self.assertEqual(op["fields"], "userEnteredValue")
            header = [cell["userEnteredValue"]["stringValue"] for cell in op["rows"][0]["values"]]
            self.assertEqual(header, labels)
        self.assertEqual(views.patch(self.example, deepcopy(self.example)), [])

    def test_only_changed_record_rows_are_patched_and_removed_values_clear(self):
        new = deepcopy(self.example)
        new["actions"].pop()
        new["actions"][0][3] = "'=literal text"
        requests = views.patch(self.example, new)
        self.assertEqual(len(requests), 1)
        op = requests[0]["updateCells"]
        self.assertEqual(op["range"], {"sheetId": views.RECORDS, "startRowIndex": 1,
                                       "endRowIndex": 3, "startColumnIndex": 11, "endColumnIndex": 21})
        text = op["rows"][0]["values"][3]["userEnteredValue"]
        self.assertEqual(text, {"stringValue": "=literal text"})
        self.assertEqual(op["rows"][1]["values"], [{}] * 10)

    def test_large_patch_is_bounded_and_excess_stops(self):
        new = deepcopy(self.blank)
        new["done"] = self.example["done"] * 201
        requests = views.patch(self.blank, new)
        self.assertEqual([len(req["updateCells"]["rows"]) for req in requests], [100, 100, 1])
        self.assertEqual([req["updateCells"]["range"]["startRowIndex"] for req in requests],
                         [1, 101, 201])
        new["done"] = self.example["done"] * views.CAP
        with self.assertRaises(ValueError):
            views.patch(self.blank, new)


class LayoutTests(unittest.TestCase):
    def test_visible_views_and_hidden_records(self):
        setup = views.setup()
        props = {op["addSheet"]["properties"]["sheetId"]: op["addSheet"]["properties"]
                 for op in setup if "addSheet" in op}
        self.assertTrue(props[views.RECORDS]["hidden"])
        self.assertEqual(props[views.RECORDS]["gridProperties"]["columnCount"], 23)
        for sid, title in ((views.ROAD, "Roadmap"), (views.ACTIONS, "Meeting actions"),
                           (views.DONE, "Completed")):
            self.assertEqual(props[sid]["title"], title)
            self.assertFalse(props[sid].get("hidden"))
            self.assertEqual(props[sid]["gridProperties"]["frozenRowCount"], 3)
        reuse = views.setup(records=42, reuse=True)
        self.assertEqual(reuse[0]["updateSheetProperties"]["properties"]["sheetId"], 42)

    def test_project_filters_the_workstream_menu_and_action_list(self):
        requests = views.workstream_filter()
        source = next(r["updateCells"] for r in requests if "updateCells" in r)
        self.assertEqual(source["range"]["startColumnIndex"], 17)
        menu = source["rows"][0]["values"][0]["userEnteredValue"]["formulaValue"]
        self.assertIn('Records!L2:L=$A$2', menu)
        self.assertIn("UNIQUE(FILTER(Records!M2:M", menu)
        self.assertIn('Records!M2:M=$E$2', views.ACTION_FORMULA)
        self.assertIn('"All workstreams"', views.ACTION_FORMULA)
        rule = next(r["setDataValidation"] for r in requests if "setDataValidation" in r)
        self.assertEqual(rule["range"]["startColumnIndex"], 4)
        self.assertIn("$R$1:", rule["rule"]["condition"]["values"][0]["userEnteredValue"])

    def test_final_formulas_and_link_columns(self):
        formulas, links, menus = {}, {}, {}
        for op in views.setup():
            if "updateCells" in op:
                write = op["updateCells"]
                area = write["range"]
                if area["startRowIndex"] == 3:
                    value = write["rows"][0]["values"][0]["userEnteredValue"]
                    formulas[area["sheetId"], area["startColumnIndex"]] = value["formulaValue"]
            if "setDataValidation" in op:
                validation = op["setDataValidation"]
                area = validation["range"]
                menus[area["sheetId"], area["startColumnIndex"]] = validation["rule"]["condition"]
            if "repeatCell" in op:
                fill = op["repeatCell"]
                if fill["fields"] == "userEnteredValue":
                    area = fill["range"]
                    links[area["sheetId"], area["startColumnIndex"]] = fill["cell"]["userEnteredValue"]["formulaValue"]
        self.assertIn("G4:I", formulas[views.ROAD, 0])
        self.assertIn("Records!L2:U", formulas[views.ACTIONS, 7])
        self.assertIn("Records!F2:J", formulas[views.DONE, 5])
        self.assertIn("HYPERLINK", links[views.ACTIONS, 6])
        self.assertIn("HYPERLINK", links[views.DONE, 4])
        self.assertEqual(menus[views.ROAD, 6]["type"], "DATE_IS_VALID")
        for sid, col in ((views.ROAD, 2), (views.ACTIONS, 0), (views.DONE, 1)):
            self.assertEqual(menus[sid, col]["type"], "ONE_OF_RANGE")


if __name__ == "__main__":
    unittest.main()
