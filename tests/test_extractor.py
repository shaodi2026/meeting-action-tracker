import random
import unittest
from datetime import date, timedelta

from meeting_action_tracker.extractor import (
    extract_action_items,
    extract_from_line,
    parse_deadline,
    parse_owner,
    week_start,
    weekday_in_week,
)
from meeting_action_tracker.parser import parse_minutes

MEETING = date(2026, 12, 7)  # a Monday


def naive_weekday(meeting: date, weekday: int, offset: int) -> date:
    """Naive reference: walk day by day to the target weekday."""
    # Find Monday of the meeting week by walking backwards.
    monday = meeting
    while monday.weekday() != 0:
        monday -= timedelta(days=1)
    target = monday + timedelta(days=7 * offset)
    while target.weekday() != weekday:
        target += timedelta(days=1)
    return target


class TestParseOwner(unittest.TestCase):
    def test_at_mention(self):
        owner, conf, _ = parse_owner("@张三 完成报告")
        self.assertEqual(owner, "张三")
        self.assertGreaterEqual(conf, 0.9)

    def test_by_pattern(self):
        owner, _, _ = parse_owner("由李四负责整理日志")
        self.assertEqual(owner, "李四")

    def test_owner_label(self):
        owner, _, _ = parse_owner("负责人：王五 补齐看板")
        self.assertEqual(owner, "王五")

    def test_name_responsible(self):
        owner, _, _ = parse_owner("赵六负责更新清单")
        self.assertEqual(owner, "赵六")

    def test_english_owner_label(self):
        owner, _, _ = parse_owner("Owner: Alice ship the fix")
        self.assertEqual(owner, "Alice")

    def test_assigned_to(self):
        owner, _, _ = parse_owner("Write docs, assigned to Bob")
        self.assertEqual(owner, "Bob")

    def test_attendee_fallback(self):
        owner, conf, _ = parse_owner("张三说他会看看这个问题", attendees=["张三", "李四"])
        self.assertEqual(owner, "张三")
        self.assertLess(conf, 0.7)

    def test_no_owner(self):
        owner, conf, _ = parse_owner("整理下周演示材料")
        self.assertIsNone(owner)
        self.assertEqual(conf, 0.0)

    def test_attendee_boost(self):
        _, conf_plain, _ = parse_owner("@张三 做事")
        _, conf_att, _ = parse_owner("@张三 做事", attendees=["张三"])
        self.assertGreater(conf_att, conf_plain)


class TestParseDeadline(unittest.TestCase):
    def test_absolute_iso(self):
        due, conf, _ = parse_deadline("2026-12-09 前提交", MEETING)
        self.assertEqual(due, date(2026, 12, 9))
        self.assertGreaterEqual(conf, 0.9)

    def test_absolute_chinese(self):
        due, _, _ = parse_deadline("截止 2026年12月12日", MEETING)
        self.assertEqual(due, date(2026, 12, 12))

    def test_month_day_uses_meeting_year(self):
        due, _, _ = parse_deadline("12月20日前完成", MEETING)
        self.assertEqual(due, date(2026, 12, 20))

    def test_days_within(self):
        due, _, _ = parse_deadline("3天内完成", MEETING)
        self.assertEqual(due, MEETING + timedelta(days=3))

    def test_zh_number_days(self):
        due, _, _ = parse_deadline("五天内完成", MEETING)
        self.assertEqual(due, MEETING + timedelta(days=5))

    def test_weeks_within(self):
        due, _, _ = parse_deadline("2周内完成", MEETING)
        self.assertEqual(due, MEETING + timedelta(days=14))

    def test_next_friday(self):
        due, _, _ = parse_deadline("下周五前提交", MEETING)
        self.assertEqual(due, date(2026, 12, 18))
        self.assertEqual(due.weekday(), 4)

    def test_this_wednesday(self):
        due, _, _ = parse_deadline("本周三前给出结论", MEETING)
        self.assertEqual(due, date(2026, 12, 9))

    def test_tomorrow(self):
        due, _, _ = parse_deadline("明天完成", MEETING)
        self.assertEqual(due, MEETING + timedelta(days=1))

    def test_day_after_tomorrow(self):
        due, _, _ = parse_deadline("后天完成", MEETING)
        self.assertEqual(due, MEETING + timedelta(days=2))

    def test_month_end(self):
        due, _, _ = parse_deadline("月底前完成", MEETING)
        self.assertEqual(due, date(2026, 12, 31))

    def test_english_within_days(self):
        due, _, _ = parse_deadline("finish within 5 days", MEETING)
        self.assertEqual(due, MEETING + timedelta(days=5))

    def test_english_next_friday(self):
        due, _, _ = parse_deadline("due next Friday", MEETING)
        self.assertEqual(due, date(2026, 12, 18))

    def test_english_absolute(self):
        due, _, _ = parse_deadline("by Dec 20, 2026", MEETING)
        self.assertEqual(due, date(2026, 12, 20))

    def test_no_deadline(self):
        due, conf, _ = parse_deadline("整理演示材料", MEETING)
        self.assertIsNone(due)
        self.assertEqual(conf, 0.0)

    def test_relative_without_meeting_date(self):
        due, conf, matched = parse_deadline("3天内完成", None)
        self.assertIsNone(due)
        self.assertEqual(conf, 0.0)
        self.assertTrue(matched)


class TestDeadlineRandomisedOracle(unittest.TestCase):
    """Randomised cross-checks against naive datetime references."""

    def test_random_days_within(self):
        rng = random.Random(20261207)
        for _ in range(60):
            meeting = date(2025, 1, 1) + timedelta(days=rng.randrange(0, 900))
            n = rng.randrange(1, 31)
            due, _, _ = parse_deadline(f"{n}天内完成", meeting)
            expected = meeting
            for _step in range(n):
                expected += timedelta(days=1)
            self.assertEqual(due, expected)

    def test_random_next_weekday(self):
        rng = random.Random(42)
        zh = ["一", "二", "三", "四", "五", "六", "日"]
        for _ in range(60):
            meeting = date(2025, 1, 1) + timedelta(days=rng.randrange(0, 900))
            wd = rng.randrange(0, 7)
            due, _, _ = parse_deadline(f"下周{zh[wd]}前提交", meeting)
            self.assertEqual(due, naive_weekday(meeting, wd, 1))
            self.assertEqual(due.weekday(), wd)

    def test_random_this_weekday(self):
        rng = random.Random(7)
        zh = ["一", "二", "三", "四", "五", "六", "日"]
        for _ in range(60):
            meeting = date(2025, 1, 1) + timedelta(days=rng.randrange(0, 900))
            wd = rng.randrange(0, 7)
            due, _, _ = parse_deadline(f"本周{zh[wd]}前提交", meeting)
            self.assertEqual(due, naive_weekday(meeting, wd, 0))

    def test_week_helpers_against_naive(self):
        rng = random.Random(99)
        for _ in range(40):
            meeting = date(2025, 1, 1) + timedelta(days=rng.randrange(0, 900))
            self.assertEqual(week_start(meeting).weekday(), 0)
            self.assertLessEqual((meeting - week_start(meeting)).days, 6)
            for offset in (0, 1, 2):
                for wd in range(7):
                    self.assertEqual(weekday_in_week(meeting, wd, offset), naive_weekday(meeting, wd, offset))


class TestExtractFromLine(unittest.TestCase):
    def test_full_extraction(self):
        item = extract_from_line("@张三 完成支付报告，2026-12-09 前提交", MEETING, item_id="A001")
        self.assertEqual(item.owner, "张三")
        self.assertEqual(item.due_date, date(2026, 12, 9))
        self.assertIn("支付报告", item.task)
        self.assertEqual(item.needs_review, [])

    def test_missing_fields_flagged(self):
        item = extract_from_line("整理下周演示材料", MEETING)
        self.assertIn("owner", item.needs_review)
        self.assertIn("due_date", item.needs_review)

    def test_confidence_recorded(self):
        item = extract_from_line("由李四负责整理日志，下周三前给出结论", MEETING)
        self.assertGreater(item.confidence["owner"], 0.8)
        self.assertGreater(item.confidence["due_date"], 0.8)
        self.assertGreater(item.overall_confidence(), 0.7)

    def test_project_from_hint(self):
        item = extract_from_line("@张三 做事，3天内完成", MEETING, project_hint="Atlas")
        self.assertEqual(item.project, "Atlas")

    def test_project_from_bracket(self):
        item = extract_from_line("[Beta] @张三 做事，3天内完成", MEETING)
        self.assertEqual(item.project, "Beta")

    def test_created_date_is_meeting_date(self):
        item = extract_from_line("@张三 做事，3天内完成", MEETING)
        self.assertEqual(item.created_date, MEETING)

    def test_extract_all_ids_sequential(self):
        minutes = parse_minutes(
            "# 会\n\n会议日期：2026-12-07\n参会人：张三、李四\n项目：Atlas\n\n## 行动项\n\n"
            "- @张三 做甲，3天内完成\n- @李四 做乙，2026-12-10 前完成\n- 做丙\n"
        )
        items = extract_action_items(minutes)
        self.assertEqual([i.id for i in items], ["A001", "A002", "A003"])
        self.assertEqual(items[0].project, "Atlas")
        self.assertIn("owner", items[2].needs_review)


if __name__ == "__main__":
    unittest.main()
