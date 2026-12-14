"""Use synthetic snapshots only. Run these tests with python3 -B test_handoff.py."""
from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import handoff
import message_rows


def task(iid, body=""):
    return ["1 Do now", "", "'Task", "'" + body if body else "", "'Recipient" if body else "",
            "", "", "", "", 10, "work", "'Details", iid]


class HandoffTest(unittest.TestCase):
    def setUp(self):
        self.old = [[""] * 12 + ["ID"], task("a#1", "one"), task("a#2", "two"), task("b"), task("c")]
        self.ov = [self.old[0][5:] + ["Message", "Select"]] + [r[5:] + ["", False] for r in self.old[1:]]
        self.msg = [["Recipient", "two", "", "", "Task", "a#2"],
                    ["Recipient", "one", "", "", "Task", "a#1"]]

    def test_protect_each_input_and_siblings(self):
        for tab, col, value in (("overview", 0, "Done"), ("overview", 1, "steer"), ("overview", 9, True),
                                ("msg", 1, ""), ("msg", 1, "one\n"), ("msg", 2, "Later"), ("msg", 3, " ")):
            with self.subTest(tab=tab, col=col, value=value):
                ov, msg = deepcopy(self.ov), deepcopy(self.msg)
                (ov if tab == "overview" else msg)[1][col] = value
                self.assertEqual(handoff.protect(ov, msg, self.old), ["a#1", "a#2"])
                new = deepcopy(self.old)
                new[2][2] = "changed sibling"
                for rows in (new, self.old[:1] + self.old[2:], self.old + [task("a#3")]):
                    with self.assertRaises(ValueError):
                        handoff.guard(ov, msg, self.old, rows)
                # Other rows may still be refreshed.
                handoff.guard(ov, msg, self.old, self.old[:-1] + [task("d")])

    def test_physical_order_and_checkbox_types(self):
        self.ov[1], self.ov[2] = self.ov[2], self.ov[1]
        self.ov[1][-1] = "FALSE"
        self.ov[2] = self.ov[2][:-2]
        self.ov[3][-1] = True
        self.ov[4][-1] = "TRUE"
        ov = {"range": "'Overview'!F3:O1002", "values": self.ov + [[], [""] * 9 + [False]]}
        msg = {"range": "Messages!A3:F1000", "values": self.msg}
        self.assertEqual(handoff.guard(ov, msg, self.old, self.old), ["a#2", "a#1", "b", "c"])
        self.assertEqual(list(handoff.select(ov, msg, self.old)["selected"]), ["b", "c"])
        self.ov[1][-1] = 1
        with self.assertRaises(ValueError):
            handoff.select(self.ov, self.msg, self.old)

    def test_selection_frozen_by_exact_id_and_input(self):
        self.ov[1][-1] = True
        self.msg[1][1] = "Private body\n"
        selected = handoff.select(self.ov, self.msg, self.old)
        self.assertNotIn("Private body", json.dumps(selected))
        self.assertEqual(list(selected["selected"]), ["a#1"])
        self.ov[3][-1] = True  # a later check never joins the run
        self.msg[0][2] = "Done"
        self.assertEqual(handoff.verify(self.ov, self.msg[::-1], self.old, selected), ["a#1"])
        for tab, col, value in (("overview", 0, "Done"), ("overview", 1, "extra"), ("overview", 9, False),
                                ("msg", 1, "Private body"), ("msg", 2, "Drop"), ("msg", 3, "steer")):
            ov, msg = deepcopy(self.ov), deepcopy(self.msg)
            (ov if tab == "overview" else msg)[1][col] = value
            with self.assertRaises(ValueError):
                handoff.verify(ov, msg, self.old, selected)
        new = deepcopy(self.old)
        new[1][3] = "'Private body\n"
        handoff.guard(self.ov, self.msg, self.old, new, selected)
        handoff.verify(self.ov, self.msg, new, selected)  # same selection after text sync
        for i in (2, 3, 4):
            changed = deepcopy(new)
            changed[i][2] = "not selected"
            with self.assertRaises(ValueError):
                handoff.guard(self.ov, self.msg, self.old, changed, selected)
        for changed in (new + [task("extra")], new[:1] + new[2:]):
            with self.assertRaises(ValueError):
                handoff.guard(self.ov, self.msg, self.old, changed, selected)

    def test_only_closure_allows_cleared_message_controls(self):
        for row in self.ov[1:3]:
            row[-1] = True
        self.msg[0][2:4] = ["Done", "verified"]
        selected = handoff.select(self.ov, self.msg, self.old)
        closing = self.old[:1] + self.old[3:]
        self.msg[0][2:4] = ["", ""]
        with self.assertRaises(ValueError):
            handoff.verify(self.ov, self.msg, self.old, selected)
        handoff.guard(self.ov, self.msg, self.old, closing, selected)
        incomplete = deepcopy(selected)
        del incomplete["selected"]["a#2"]["fingerprint"]
        with self.assertRaises(ValueError):
            handoff.guard(self.ov, self.msg, self.old, closing, incomplete)
        self.assertTrue(message_rows.plan(self.msg, self.old, closing))
        for col, value in ((1, "changed"), (2, "Drop"), (3, "new steer")):
            msg = deepcopy(self.msg)
            msg[0][col] = value
            with self.assertRaises(ValueError):
                handoff.guard(self.ov, msg, self.old, closing, selected)

    def test_identity_failures_and_empty_selection(self):
        selected = handoff.select(self.ov, self.msg, self.old)
        self.assertEqual(selected, {"selected": {}})
        with self.assertRaises(ValueError):
            handoff.guard(self.ov, self.msg, self.old, self.old[:-1], selected)
        for bad in (self.ov[1:], self.ov + [self.ov[2]], self.ov[:2] + [[]] + self.ov[2:],
                    self.ov[:-1], [r[:8] for r in self.ov], {"values": self.ov, "range": "Overview!F4:O"}):
            with self.assertRaises(ValueError):
                handoff.select(bad, self.msg, self.old)
        for bad in ([], self.msg[1:], self.msg * 2):
            with self.assertRaises(ValueError):
                handoff.guard(self.ov, bad, self.old, self.old)

    def test_cli_in_private_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("handoff.py", "message_rows.py"):
                shutil.copy(Path(__file__).with_name(name), folder)
            self.ov[2][-1] = True
            for name, value in (("overview", self.ov), ("messages", self.msg), ("sheet_live", {"Loops": self.old})):
                (folder / (name + ".json")).write_text(json.dumps(value))

            def run(mode, *args):
                return subprocess.run([sys.executable, "-B", "handoff.py", mode, "overview.json", "messages.json", *args],
                                      cwd=folder, capture_output=True, text=True)
            self.assertEqual(json.loads(run("protect").stdout), ["a#1", "a#2"])
            (folder / "selection.json").write_text(run("select").stdout)
            self.assertEqual(json.loads(run("verify", "selection.json").stdout), ["a#2"])
            self.ov[2][-1] = False
            (folder / "overview.json").write_text(json.dumps(self.ov))
            self.assertNotEqual(run("verify", "selection.json").returncode, 0)


if __name__ == "__main__":
    unittest.main()
