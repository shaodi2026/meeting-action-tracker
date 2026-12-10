import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from meeting_action_tracker.cli import main

MINUTES = """# 产品周会

会议日期：2026-12-07
参会人：张三、李四
项目：Atlas

## 行动项

- @张三 完成支付报告，2026-12-09 前提交
- 由李四负责整理日志，下周三前给出结论
- 整理演示材料
"""


def run_cli(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.minutes = Path(self.tmp.name) / "minutes.md"
        self.minutes.write_text(MINUTES, encoding="utf-8")
        self.db = str(Path(self.tmp.name) / "db.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_parse_json(self):
        code, out, _ = run_cli(["parse", str(self.minutes)])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(len(payload["items"]), 3)
        self.assertEqual(payload["items"][0]["owner"], "张三")
        self.assertEqual(payload["items"][0]["due_date"], "2026-12-09")

    def test_parse_text_format(self):
        code, out, _ = run_cli(["parse", str(self.minutes), "--format", "text"])
        self.assertEqual(code, 0)
        self.assertIn("Action items: 3", out)
        self.assertIn("A001", out)

    def test_parse_output_saves_db(self):
        code, _, _ = run_cli(["parse", str(self.minutes), "--output", self.db])
        self.assertEqual(code, 0)
        data = json.loads(Path(self.db).read_text(encoding="utf-8"))
        self.assertEqual(len(data["items"]), 3)

    def test_parse_missing_file_errors(self):
        code, _, err = run_cli(["parse", str(Path(self.tmp.name) / "nope.md")])
        self.assertEqual(code, 2)
        self.assertIn("error", err)

    def test_track_update_status(self):
        run_cli(["parse", str(self.minutes), "--output", self.db])
        code, out, _ = run_cli(["track", "--db", self.db, "--id", "A001", "--status", "done", "--on", "2026-12-09"])
        self.assertEqual(code, 0)
        item = json.loads(out)
        self.assertEqual(item["status"], "done")
        self.assertEqual(item["completed_date"], "2026-12-09")
        # Persisted to disk.
        data = json.loads(Path(self.db).read_text(encoding="utf-8"))
        self.assertEqual(data["items"][0]["status"], "done")

    def test_track_illegal_transition_errors(self):
        run_cli(["parse", str(self.minutes), "--output", self.db])
        run_cli(["track", "--db", self.db, "--id", "A001", "--status", "done", "--on", "2026-12-09"])
        code, _, err = run_cli(["track", "--db", self.db, "--id", "A001", "--status", "cancelled"])
        self.assertEqual(code, 2)
        self.assertIn("illegal transition", err)

    def test_track_assign_owner_and_due(self):
        run_cli(["parse", str(self.minutes), "--output", self.db])
        code, out, _ = run_cli(["track", "--db", self.db, "--id", "A003", "--owner", "张三", "--due", "2026-12-11"])
        self.assertEqual(code, 0)
        item = json.loads(out)
        self.assertEqual(item["owner"], "张三")
        self.assertEqual(item["needs_review"], [])

    def test_track_list(self):
        run_cli(["parse", str(self.minutes), "--output", self.db])
        code, out, _ = run_cli(["track", "--db", self.db, "--list"])
        self.assertEqual(code, 0)
        self.assertIn("Total: 3", out)

    def test_escalate_preview(self):
        run_cli(["parse", str(self.minutes), "--output", self.db])
        code, out, _ = run_cli(["escalate", "--db", self.db, "--as-of", "2026-12-14"])
        self.assertEqual(code, 0)
        self.assertIn("A001", out)

    def test_escalate_apply_persists(self):
        run_cli(["parse", str(self.minutes), "--output", self.db])
        code, _, _ = run_cli(["escalate", "--db", self.db, "--as-of", "2026-12-14", "--apply"])
        self.assertEqual(code, 0)
        data = json.loads(Path(self.db).read_text(encoding="utf-8"))
        logs = [i for i in data["items"] if i["escalation_log"]]
        self.assertTrue(logs)

    def test_escalate_json(self):
        run_cli(["parse", str(self.minutes), "--output", self.db])
        code, out, _ = run_cli(["escalate", "--db", self.db, "--as-of", "2026-12-14", "--format", "json"])
        self.assertEqual(code, 0)
        records = json.loads(out)
        self.assertTrue(records)
        self.assertIn("level", records[0])

    def test_weekly_markdown(self):
        run_cli(["parse", str(self.minutes), "--output", self.db])
        code, out, _ = run_cli(["weekly", "--db", self.db, "--week-of", "2026-12-07", "--as-of", "2026-12-14"])
        self.assertEqual(code, 0)
        self.assertIn("会议行动项周报", out)
        self.assertIn("按人汇总", out)

    def test_weekly_json(self):
        run_cli(["parse", str(self.minutes), "--output", self.db])
        code, out, _ = run_cli(["weekly", "--db", self.db, "--week-of", "2026-12-07", "--format", "json"])
        self.assertEqual(code, 0)
        stats = json.loads(out)
        self.assertEqual(stats["total"], 3)

    def test_weekly_output_file(self):
        run_cli(["parse", str(self.minutes), "--output", self.db])
        report = Path(self.tmp.name) / "weekly.md"
        code, _, _ = run_cli(["weekly", "--db", self.db, "--week-of", "2026-12-07", "--output", str(report)])
        self.assertEqual(code, 0)
        self.assertIn("周报", report.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
