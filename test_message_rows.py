"""Use synthetic Loops and a private copy for all message patch tests."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import message_rows as messages
import sheet


def loop(iid, text="", recipient="'Recipient"):
    return ["", "", "'Title", sheet.t(text), recipient if text else ""] + [""] * 7 + [iid]


def live(iid, text, action="", steer="", recipient="Recipient"):
    return [recipient, text, action, steer, "Task →", iid]


def patch(snapshot, old, new):
    return messages.plan(snapshot, [sheet.HEADER] + old, [sheet.HEADER] + new)


class MessageRowsTest(unittest.TestCase):
    def test_literal_body_and_task_links(self):
        link = sheet.hyperlink("https://example.org/", 'Example "team"')
        rows = [loop("empty"), loop("m#1", "'tis"), loop("m#2", "2026-12-14", link)]
        raw = loop("m", "text")
        raw[3] = "=1+2"
        result = messages.initial_rows([sheet.HEADER] + rows + [raw])
        self.assertEqual([r[5] for r in result], ["m#1", "m#2", "m"])
        self.assertEqual(result[1][0], link)
        for r, body in zip(result, ["'tis", "2026-12-14", "=1+2"]):
            self.assertEqual(sheet.cell(r[1]), {"userEnteredValue": {"stringValue": body}})
            self.assertEqual(r[2:4], ["", ""])
            self.assertIn("MATCH(INDEX(F:F,ROW()),Overview!M:M,0)", r[4])
        snapshot = [live("m#2", "2026-12-14", recipient='Example "team"'), live("m#1", "'tis")]
        self.assertEqual(patch(snapshot, rows, rows[::-1]), [])
        snapshot[0][0] = link
        self.assertEqual(patch(snapshot, rows, rows), [])

    def test_merged_edit_only_resizes(self):
        old, new = [loop("m", "old")], [loop("m", "new")]
        requests = patch([live("m", "new", "Draft in Slack", "keep")], old, new)
        self.assertEqual([list(r) for r in requests], [["autoResizeDimensions"]])
        requests = patch([live("m", "old")], old, new)
        self.assertEqual(requests[0]["updateCells"]["start"],
                         {"sheetId": 108, "columnIndex": 1, "rowIndex": 2})
        self.assertEqual(requests[0]["updateCells"]["rows"][0]["values"], [sheet.cell("'new")])
        self.assertIn("autoResizeDimensions", requests[1])

    def test_unrelated_refresh_leaves_live_edits_pending(self):
        for body in ("my edit", "", None):
            with self.subTest(body=body):
                old = [loop("a", "old"), loop("m", "saved")]
                new = [loop("a", "new"), loop("m", "saved"), loop("c", "extra")]
                snapshot = [live("a", "old"), live("m", body, "Draft in Slack", "keep")]
                self.assertEqual(patch(snapshot, old, old), [])
                requests = patch(snapshot, old, new)
                writes = [r["updateCells"] for r in requests if "updateCells" in r]
                self.assertEqual([w["start"]["rowIndex"] for w in writes], [2, 4, 4])
                self.assertEqual(snapshot[1], live("m", body, "Draft in Slack", "keep"))
                self.assertEqual(old[1], loop("m", "saved"))
                self.assertEqual(new[1], loop("m", "saved"))
                self.assertEqual(patch([live("m", body)], [old[1]], [new[1]]), [])
                with self.assertRaises(ValueError):
                    patch([live("m", body)], [old[1]], [])

    def test_pending_controls_block_generated_changes(self):
        old = [loop("m", "saved")]
        for action, steer in (("Done", ""), ("", "keep")):
            for body, wanted, recipient in (("saved", "new", "'Recipient"),
                                             ("saved", "saved", "'Other"),
                                             ("new", "new", "'Other")):
                with self.subTest(action=action, steer=steer, body=body, recipient=recipient):
                    with self.assertRaises(ValueError):
                        patch([live("m", body, action, steer)], old, [loop("m", wanted, recipient)])
        with self.assertRaises(ValueError):
            patch([live("m", "edited")], old, [loop("m", "saved", "'Other")])

    def test_move_delete_add(self):
        old = [loop(i, i) for i in ("a", "b", "c", "d")]
        new = [loop("e", "=2+3"), loop("a", "a", "'Changed"), loop("b", "b2"), loop("d")]
        snapshot = [live("a", "a"), live("d", "d"), live("b", "b"), live("c", "c")]
        requests = patch({"range": "Messages!A3:F1000", "values": snapshot}, old, new)
        deletes = [r["deleteRange"]["range"]["startRowIndex"] for r in requests if "deleteRange" in r]
        self.assertEqual(deletes, [5, 3])
        writes = [r["updateCells"] for r in requests if "updateCells" in r]
        positions = [(w["start"]["rowIndex"], w["start"]["columnIndex"]) for w in writes]
        self.assertEqual(positions, [(2, 0), (4, 1), (4, 0), (4, 4)])
        self.assertEqual(writes[-2]["rows"][0]["values"][1], {"userEnteredValue": {"stringValue": "=2+3"}})
        self.assertEqual(writes[-1]["rows"][0]["values"][-1], sheet.cell("e"))
        self.assertEqual(requests[-1]["autoResizeDimensions"]["dimensions"],
                         {"sheetId": 108, "dimension": "ROWS", "startIndex": 3, "endIndex": 5})
        for w in writes:
            for row in w["rows"]:
                col = w["start"]["columnIndex"]
                self.assertFalse(set(range(col, col + len(row["values"]))) & {2, 3})

    def test_unresolved_input_and_identity(self):
        old = [loop("m", "old")]
        for row in (live("m", "old", "Done"), live("m", "old", "", "edit"), live("m", "rewritten")):
            with self.assertRaises(ValueError):
                patch([row], old, [])
        valid = live("m", "old")
        for snapshot in ([], [valid, valid], [valid[:-1]], [live("x", "old")], [live("m", "")],
                         [live("m", "edit")], [live("m", "old", recipient="Other")]):
            with self.assertRaises(ValueError):
                patch(snapshot, old, [loop("m", "new")])
        with self.assertRaises(ValueError):
            patch([valid], old, old + old)

    def test_cli_writes_and_invalidates_plan_only_in_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("message_rows.py", "sheet.py", "build.py"):
                shutil.copy(Path(__file__).with_name(name), folder)
            for name, body in (("sheet_live.json", "old"), ("sheet_rows.json", "new")):
                (folder / name).write_text(json.dumps({"Loops": [sheet.HEADER, loop("m", body)]}))
            path = folder / "live.json"
            out = folder / "message_plan.json"
            cli = [sys.executable, "-B", "message_rows.py", "live.json"]
            path.write_text(json.dumps({"values": [live("m", "old")]}))
            subprocess.run(cli, cwd=folder, check=True, capture_output=True)
            self.assertEqual(len(json.loads(out.read_text())), 2)
            path.write_text(json.dumps([live("m", "conflict")]))
            self.assertNotEqual(subprocess.run(cli, cwd=folder, capture_output=True).returncode, 0)
            self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
