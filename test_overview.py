"""Integration tests use a private copy and never access the live sheet."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import handoff
import overview
import sheet


def task(uid):
    return ["1 Do now", "", "'Check "+uid, "", "", "", "", "", "", 10, "ops", "", uid]


class TestOverview(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        replacement = patch.object(sheet, "HERE", self.root)
        replacement.start()
        self.addCleanup(replacement.stop)
        self.old = [sheet.HEADER, task("one"), task("two"), task("three")]
        self.fresh = copy.deepcopy(self.old)
        self.inputs = [r[5:]+["","FALSE"] for r in self.old]
        self.inputs[0][-2:] = ["Message","Select"]
        self.inputs[1][0] = "Later"
        self.inputs[2][-1] = True
        self.messages = []
        self.save('sheet_live.json',{"Loops":self.old})

    def save(self,name,values):
        file = self.root/name
        file.write_text(json.dumps(values))
        return file

    def plan(self,manual=None):
        self.save("sheet_rows.json",{"Loops":self.fresh})
        return sheet.plan(self.save("tasks", self.inputs),overview.SID,self.save("messages",self.messages),
                          self.save("selection",manual) if manual is not None else None)

    def test_calendar_changes_do_not_block_or_modify_pending_or_unselected_tasks(self):
        self.old[1][:2] = ["3 Plan", "2020-03-10"]
        self.fresh[1][:2] = ["1 Do now", "2020-03-10"]
        self.save("sheet_live.json", {"Loops":self.old})
        self.assertEqual(self.plan(), [])
        self.assertEqual(json.loads((self.root / "sheet_rows.json").read_text())["Loops"], self.old)
        self.inputs[1][0] = ""
        choice = handoff.select(self.inputs, [], self.old)
        self.assertEqual(self.plan(choice), [])
        self.assertEqual(self.plan()[0]["updateCells"]["start"]["columnIndex"], 0)
        self.fresh[1][2] = "'Unsafe extra edit"
        with self.assertRaises(ValueError):
            self.plan(choice)

    def test_manual_rewrite_requires_matching_message_and_explicit_choice(self):
        self.old[2][3:5] = ["'old", "'recipient"]
        self.fresh[2][3:5] = ["'new", "'recipient"]
        self.save("sheet_live.json", {"Loops":self.old})
        self.messages = [["recipient", "old", "Rewrite output", "shorten", "Task", "two"]]
        with self.assertRaises(ValueError):
            self.plan()
        choice = handoff.select(self.inputs, self.messages, self.old)
        self.assertEqual(self.plan(choice)[0]["updateCells"]["start"],
                         dict(sheetId=108, rowIndex=2, columnIndex=1))
        self.messages[0][1] = "unsaved edit"
        with self.assertRaises(ValueError):
            self.plan(choice)
        with self.assertRaises(ValueError):
            self.plan(handoff.select(self.inputs, self.messages, self.old))
        self.inputs[2][0] = "Draft in Gmail"
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            handoff.select(self.inputs, self.messages, self.old)

    def test_sweep_keeps_pending_and_adds_controls(self):
        self.assertEqual(self.plan(),[])
        self.fresh.pop()
        self.fresh.append(task("new"))
        changes = self.plan()
        self.assertEqual(changes[0]["deleteDimension"]["range"]["startIndex"],5)
        self.assertIn("appendCells",changes[1])
        self.assertEqual([q["repeatCell"]["range"]["startColumnIndex"] for q in changes[2:4]],[13,15])
        self.assertIn("$M6",changes[2]["repeatCell"]["cell"]["userEnteredValue"]["formulaValue"])
        self.assertIn("$M6",changes[3]["repeatCell"]["cell"]["userEnteredValue"]["formulaValue"])
        self.assertEqual(changes[4]["setDataValidation"]["range"]["startRowIndex"],5)
        self.assertEqual(changes[-1]["sortRange"]["range"],sheet.grid(overview.SID,3,6,0,16))
        self.fresh[1][0]="5 Later"
        with self.assertRaises(ValueError):
            self.plan()

    def test_selected_only_and_stale_selection(self):
        choice = handoff.select(self.inputs,[],self.old)
        self.assertEqual(list(choice["selected"]),["two"])
        self.fresh[2][2]="'Revised two"
        with self.assertRaises(ValueError):
            self.plan()
        self.assertEqual(self.plan(choice)[0]["updateCells"]["start"]["rowIndex"],4)
        self.fresh[1][0]="5 Later"
        with self.assertRaises(ValueError):
            self.plan(choice)
        self.fresh[1][0]="1 Do now"
        self.inputs[2][-1]=False
        with self.assertRaises(ValueError):
            self.plan(choice)
        with self.assertRaises(ValueError):
            self.plan({"selected":{}})

    def test_sorted_physical_positions(self):
        self.inputs[1], self.inputs[3] = self.inputs[3], self.inputs[1]
        self.fresh[3][2]="'Other task"
        ops = self.plan()
        self.assertEqual(ops[0]["updateCells"]["start"],dict(sheetId=overview.SID,rowIndex=3,columnIndex=2))
