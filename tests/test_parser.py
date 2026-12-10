import unittest
from datetime import date

from meeting_action_tracker.parser import parse_date_text, parse_minutes

SAMPLE = """# 产品周会

会议日期：2026-12-07
参会人：张三、李四、王五
项目：Atlas

## 进度

核心链路稳定。

## 行动项

- @张三 完成报告，2026-12-09 前提交
- 由李四负责整理日志，下周三前给出结论
"""


class TestParseDateText(unittest.TestCase):
    def test_iso_date(self):
        self.assertEqual(parse_date_text("2026-12-07"), date(2026, 12, 7))

    def test_slash_date(self):
        self.assertEqual(parse_date_text("2026/1/5"), date(2026, 1, 5))

    def test_chinese_date(self):
        self.assertEqual(parse_date_text("2026年12月7日"), date(2026, 12, 7))

    def test_embedded_date(self):
        self.assertEqual(parse_date_text("会议在 2026-03-02 召开"), date(2026, 3, 2))

    def test_no_date(self):
        self.assertIsNone(parse_date_text("没有日期"))

    def test_invalid_date(self):
        self.assertIsNone(parse_date_text("2026-13-40"))

    def test_empty(self):
        self.assertIsNone(parse_date_text(""))


class TestParseMinutes(unittest.TestCase):
    def test_title_from_h1(self):
        self.assertEqual(parse_minutes(SAMPLE).title, "产品周会")

    def test_date_parsed(self):
        self.assertEqual(parse_minutes(SAMPLE).meeting_date, date(2026, 12, 7))

    def test_attendees(self):
        self.assertEqual(parse_minutes(SAMPLE).attendees, ["张三", "李四", "王五"])

    def test_project_hint(self):
        self.assertEqual(parse_minutes(SAMPLE).project_hint, "Atlas")

    def test_topics_present(self):
        headings = [t.heading for t in parse_minutes(SAMPLE).topics]
        self.assertIn("进度", headings)
        self.assertIn("行动项", headings)

    def test_paragraph_captured(self):
        minutes = parse_minutes(SAMPLE)
        progress = [t for t in minutes.topics if t.heading == "进度"][0]
        self.assertTrue(any("核心链路" in p for p in progress.paragraphs))

    def test_action_lines_count(self):
        self.assertEqual(len(parse_minutes(SAMPLE).action_lines), 2)

    def test_missing_fields_reported(self):
        minutes = parse_minutes("随便写点什么")
        self.assertIn("date", minutes.missing_fields())
        self.assertIn("attendees", minutes.missing_fields())
        self.assertTrue(any("missing field" in w for w in minutes.warnings))

    def test_fallback_date_used_with_warning(self):
        minutes = parse_minutes("# 会议\n\n参会人：张三\n\n## 议题\n\n讨论。", fallback_date=date(2026, 1, 1))
        self.assertEqual(minutes.meeting_date, date(2026, 1, 1))
        self.assertTrue(any("fallback" in w for w in minutes.warnings))

    def test_title_label(self):
        minutes = parse_minutes("会议主题：季度复盘\n日期：2026-12-01\n参会人：李四\n\n正文。")
        self.assertEqual(minutes.title, "季度复盘")

    def test_english_labels(self):
        minutes = parse_minutes("# Sync\n\nDate: 2026-12-07\nAttendees: Alice, Bob\n\n## Actions\n\n- Alice to ship the fix by 2026-12-09\n")
        self.assertEqual(minutes.attendees, ["Alice", "Bob"])
        self.assertEqual(minutes.meeting_date, date(2026, 12, 7))

    def test_attendee_role_parenthesis_stripped(self):
        minutes = parse_minutes("# 会\n\n参会人：张三（产品）、李四（研发）\n\n## 议题\n\n讨论。")
        self.assertEqual(minutes.attendees, ["张三", "李四"])

    def test_checkbox_action_line(self):
        minutes = parse_minutes("# 会\n\n会议日期：2026-12-07\n参会人：张三\n\n## 行动项\n\n- [ ] @张三 写文档，3天内完成\n")
        self.assertEqual(len(minutes.action_lines), 1)

    def test_empty_input_tolerant(self):
        minutes = parse_minutes("")
        self.assertIsNone(minutes.meeting_date)
        self.assertTrue(minutes.warnings)

    def test_to_dict_shape(self):
        data = parse_minutes(SAMPLE).to_dict()
        self.assertEqual(data["date"], "2026-12-07")
        self.assertEqual(data["missing_fields"], [])
        self.assertIn("topics", data)

    def test_no_action_warning(self):
        minutes = parse_minutes("# 会\n\n会议日期：2026-12-07\n参会人：张三\n\n## 议题\n\n只是讨论，没有结论。")
        self.assertTrue(any("no action" in w for w in minutes.warnings))


if __name__ == "__main__":
    unittest.main()
