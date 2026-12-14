"""Install and first refresh in private temporary folders. No live accounts."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


class InstallTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for file in ("planner.py", "overview.py", "planner_layout.py", "sheet.py", "build.py",
                     "views.py", "handoff.py", "message_rows.py"):
            shutil.copy(HERE/file, self.root/file)
        self.cli("planner.py","init","--timezone","UTC")

    def cli(self,*args,fail=False):
        result = subprocess.run([sys.executable, "-B",*args],cwd=self.root,capture_output=True,text=True)
        self.assertEqual(result.returncode == 0, not fail, result.stderr)
        return result.stdout

    def load(self,name):
        return json.loads((self.root/name).read_text())

    def save(self,name,value):
        (self.root/name).write_text(json.dumps(value))

    def test_no_overwrite_or_wrong_target(self):
        self.cli("planner.py","init",fail=True)
        for book,tab in (("bad","0"),("example-workbook-id-01","100"),("example-workbook-id-01","-1")):
            self.cli("planner.py","setup",book,tab,fail=True)
        self.assertFalse((self.root/"sheet_setup.json").exists())
        self.cli("planner.py","setup","example-workbook-id-01","0")
        self.cli("planner.py","setup","example-workbook-id-01","0",fail=True)
        self.cli("planner.py","accept")
        self.cli("planner.py","accept",fail=True)
        self.cli("planner.py","setup","example-workbook-id-01","0",fail=True)
        self.assertEqual(self.load("sheet_live.json")["records_id"],0)

    def test_blank_install_to_first_refresh(self):
        self.cli("planner.py","setup","example-workbook-id-01","42")
        requests=self.load("sheet_setup.json")
        self.assertFalse(any("deleteSheet" in req for req in requests))
        props=[req["addSheet"]["properties"] for req in requests if "addSheet" in req]
        self.assertEqual(len({p["sheetId"] for p in props}),len(props))
        self.assertEqual([p["title"] for p in props if not p.get("hidden")],
                         ["Overview","Messages","Roadmap","Meeting actions","Completed"])
        self.assertNotIn("Example workshop",json.dumps(requests))
        self.assertIn("Tick one or more boxes",json.dumps(requests))
        self.cli("planner.py","accept")
        first=self.load("sheet_live.json")
        self.assertEqual(len(first["Loops"]),1)
        self.assertEqual(first["reports"]["actions"],[])
        data=json.loads((HERE/"loops.example.json").read_text())
        data["meta"]["sheet"]=self.load("loops.json")["meta"]["sheet"]
        self.save("loops.json",data)
        shutil.copy(HERE/"meeting_actions.example.json",self.root/"meeting_actions.json")
        self.save("ov.json",[first["Loops"][0][5:]+["Message","Select"]])
        self.save("msg.json",[])
        self.cli("build.py")
        self.cli("sheet.py")
        self.cli("sheet.py","plan","ov.json","100","msg.json")
        batch=self.load("sheet_plan.json")
        self.assertTrue(any("appendCells" in r for r in batch))
        self.assertTrue(any(r.get("updateCells",{}).get("range",{}).get("sheetId")==42 for r in batch))
        self.assertTrue(any("setDataValidation" in r for r in batch))
        self.cli("planner.py","accept")
        saved=self.load("sheet_live.json")
        self.assertEqual(len(saved["Loops"]),3)
        self.assertEqual(len(saved["reports"]["actions"]),2)
        self.assertEqual(len(saved["reports"]["done"]),1)

    def test_stale_records_do_not_advance_the_snapshot(self):
        self.cli("planner.py","setup","example-workbook-id-01","1")
        self.save("meeting_actions.json",json.loads((HERE/"meeting_actions.example.json").read_text()))
        self.cli("planner.py","accept",fail=True)
        self.assertFalse((self.root/"sheet_live.json").exists())


if __name__=="__main__":
    unittest.main()
