import random
import unittest
from datetime import date, timedelta

from meeting_action_tracker.models import ActionItem, ActionStatus
from meeting_action_tracker.report import (
    WeeklyReportGenerator,
    render_weekly_markdown,
    week_bounds,
    weekly_stats,
)
from meeting_action_tracker.tracker import ActionTracker

START, END = date(2026, 12, 7), date(2026, 12, 13)
AS_OF = date(2026, 12, 14)


def make_item(item_id, **kwargs):
    kwargs.setdefault("task", f"任务{item_id}")
    kwargs.setdefault("created_date", date(2026, 12, 7))
    return ActionItem(id=item_id, **kwargs)


def sample_items():
    return [
        make_item("A001", owner="张三", project="Atlas", due_date=date(2026, 12, 9),
                  status=ActionStatus.DONE, completed_date=date(2026, 12, 9)),
        make_item("A002", owner="李四", project="Atlas", due_date=date(2026, 12, 10)),
        make_item("A003", owner="张三", project="Beta", due_date=date(2026, 12, 20)),
        make_item("A004", owner=None, project=None, due_date=None, created_date=date(2026, 11, 30)),
    ]


def naive_stats(items, start, end, as_of):
    """Independent naive recount used as the oracle."""
    total = len(items)
    done = sum(1 for i in items if i.status.value == "done")
    cancelled = sum(1 for i in items if i.status.value == "cancelled")
    overdue = [i for i in items if i.status.value in ("pending", "in_progress")
               and i.due_date is not None and (as_of - i.due_date).days > 0]
    new = [i for i in items if i.created_date is not None and start <= i.created_date <= end]
    closed = [i for i in items if i.completed_date is not None and start <= i.completed_date <= end]
    denom = total - cancelled
    rate = round(done / denom, 4) if denom else 0.0
    return total, done, cancelled, len(overdue), len(new), len(closed), rate


class TestWeekBounds(unittest.TestCase):
    def test_monday_input(self):
        self.assertEqual(week_bounds(date(2026, 12, 7)), (date(2026, 12, 7), date(2026, 12, 13)))

    def test_sunday_input(self):
        self.assertEqual(week_bounds(date(2026, 12, 13)), (date(2026, 12, 7), date(2026, 12, 13)))

    def test_midweek_input(self):
        start, end = week_bounds(date(2026, 12, 10))
        self.assertEqual((end - start).days, 6)
        self.assertEqual(start.weekday(), 0)


class TestWeeklyStats(unittest.TestCase):
    def test_totals(self):
        stats = weekly_stats(sample_items(), START, END, AS_OF)
        self.assertEqual(stats["total"], 4)
        self.assertEqual(stats["done"], 1)
        self.assertEqual(stats["open"], 3)

    def test_completion_rate(self):
        stats = weekly_stats(sample_items(), START, END, AS_OF)
        self.assertEqual(stats["completion_rate"], 0.25)

    def test_overdue_list(self):
        stats = weekly_stats(sample_items(), START, END, AS_OF)
        self.assertEqual(stats["overdue_count"], 1)
        self.assertEqual(stats["overdue"][0]["id"], "A002")
        self.assertEqual(stats["overdue"][0]["overdue_days"], 4)

    def test_new_and_closed(self):
        stats = weekly_stats(sample_items(), START, END, AS_OF)
        self.assertEqual(stats["new_count"], 3)
        self.assertEqual(stats["closed_count"], 1)
        self.assertEqual(stats["closed_items"], ["A001"])

    def test_by_person(self):
        stats = weekly_stats(sample_items(), START, END, AS_OF)
        self.assertEqual(stats["by_person"]["张三"]["total"], 2)
        self.assertEqual(stats["by_person"]["张三"]["completion_rate"], 0.5)
        self.assertEqual(stats["by_person"]["未指定"]["total"], 1)

    def test_by_project(self):
        stats = weekly_stats(sample_items(), START, END, AS_OF)
        self.assertEqual(stats["by_project"]["Atlas"]["total"], 2)
        self.assertEqual(stats["by_project"]["未分类项目"]["total"], 1)

    def test_empty_items(self):
        stats = weekly_stats([], START, END, AS_OF)
        self.assertEqual(stats["total"], 0)
        self.assertEqual(stats["completion_rate"], 0.0)
        self.assertEqual(stats["overdue"], [])

    def test_cancelled_excluded_from_rate(self):
        items = [
            make_item("A001", status=ActionStatus.DONE),
            make_item("A002", status=ActionStatus.CANCELLED),
            make_item("A003"),
        ]
        stats = weekly_stats(items, START, END, AS_OF)
        self.assertEqual(stats["completion_rate"], 0.5)

    def test_red_items(self):
        items = [make_item("A001", owner="张三", due_date=date(2026, 12, 1))]
        stats = weekly_stats(items, START, END, AS_OF)
        self.assertEqual(stats["red_items"], ["A001"])
        self.assertEqual(stats["red_count"], 1)


class TestWeeklyStatsOracle(unittest.TestCase):
    def test_random_items_against_naive(self):
        rng = random.Random(20261210)
        owners = ["张三", "李四", "王五", None]
        projects = ["Atlas", "Beta", None]
        for trial in range(30):
            items = []
            for n in range(rng.randrange(0, 40)):
                status = rng.choice(list(ActionStatus))
                created = date(2026, 11, 1) + timedelta(days=rng.randrange(0, 60))
                due = None if rng.random() < 0.2 else date(2026, 11, 1) + timedelta(days=rng.randrange(0, 60))
                completed = created + timedelta(days=rng.randrange(0, 10)) if status is ActionStatus.DONE else None
                items.append(ActionItem(
                    id=f"A{n:03d}", task="t", owner=rng.choice(owners),
                    project=rng.choice(projects), status=status,
                    created_date=created, due_date=due, completed_date=completed,
                ))
            stats = weekly_stats(items, START, END, AS_OF)
            expected = naive_stats(items, START, END, AS_OF)
            got = (stats["total"], stats["done"], stats["cancelled"],
                   stats["overdue_count"], stats["new_count"], stats["closed_count"],
                   stats["completion_rate"])
            self.assertEqual(got, expected, f"trial {trial}")
            # Per-person totals must sum to the grand total.
            self.assertEqual(sum(s["total"] for s in stats["by_person"].values()), stats["total"])
            self.assertEqual(sum(s["total"] for s in stats["by_project"].values()), stats["total"])


class TestRenderMarkdown(unittest.TestCase):
    def test_contains_sections(self):
        text = render_weekly_markdown(sample_items(), START, END, AS_OF)
        for heading in ("总览", "按人汇总", "按项目汇总", "逾期清单", "本周新增", "本周关闭"):
            self.assertIn(heading, text)

    def test_contains_overdue_row(self):
        text = render_weekly_markdown(sample_items(), START, END, AS_OF)
        self.assertIn("A002", text)
        self.assertIn("25.0%", text)

    def test_empty_report(self):
        text = render_weekly_markdown([], START, END, AS_OF)
        self.assertIn("本周无逾期", text)
        self.assertIn("行动项总数：0", text)

    def test_red_marker(self):
        items = [make_item("A001", owner="张三", due_date=date(2026, 12, 1))]
        text = render_weekly_markdown(items, START, END, AS_OF)
        self.assertIn("🔴", text)
        self.assertIn("标红周报", text)

    def test_generator_wrapper(self):
        tracker = ActionTracker(sample_items())
        generator = WeeklyReportGenerator(tracker)
        stats = generator.stats(date(2026, 12, 9), AS_OF)
        self.assertEqual(stats["week_start"], "2026-12-07")
        self.assertIn("周报", generator.markdown(date(2026, 12, 9), AS_OF))


if __name__ == "__main__":
    unittest.main()
