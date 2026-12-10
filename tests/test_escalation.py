import random
import unittest
from datetime import date, timedelta

from meeting_action_tracker.escalation import (
    EscalationEngine,
    build_message,
    escalation_list_text,
    evaluate_item,
    level_for_overdue_days,
    recipients_for,
)
from meeting_action_tracker.models import ActionItem, ActionStatus, EscalationLevel
from meeting_action_tracker.tracker import ActionTracker


def naive_level(overdue_days: int) -> EscalationLevel:
    """Independent threshold reference."""
    if overdue_days >= 7:
        return EscalationLevel.RED_WEEKLY
    if overdue_days >= 3:
        return EscalationLevel.CC_MANAGER
    if overdue_days >= 1:
        return EscalationLevel.REMIND_OWNER
    return EscalationLevel.NONE


def make_item(item_id="A001", **kwargs):
    kwargs.setdefault("task", "做事")
    kwargs.setdefault("owner", "张三")
    kwargs.setdefault("due_date", date(2026, 12, 9))
    return ActionItem(id=item_id, **kwargs)


class TestLevelOracle(unittest.TestCase):
    def test_thresholds_exhaustive(self):
        for days in range(-5, 40):
            self.assertEqual(level_for_overdue_days(days), naive_level(days), f"days={days}")

    def test_random_items_against_naive(self):
        rng = random.Random(2026)
        as_of = date(2026, 12, 31)
        for n in range(80):
            due = as_of + timedelta(days=rng.randrange(-30, 10))
            status = rng.choice(list(ActionStatus))
            item = make_item(f"A{n:03d}", due_date=due, status=status)
            overdue = (as_of - due).days if status.is_open and (as_of - due).days > 0 else 0
            expected = naive_level(overdue) if status.is_open else EscalationLevel.NONE
            self.assertEqual(evaluate_item(item, as_of), expected)


class TestEscalationEngine(unittest.TestCase):
    def test_not_overdue_no_escalation(self):
        item = make_item(due_date=date(2026, 12, 20))
        self.assertEqual(evaluate_item(item, date(2026, 12, 14)), EscalationLevel.NONE)

    def test_due_today_no_escalation(self):
        item = make_item(due_date=date(2026, 12, 14))
        self.assertEqual(evaluate_item(item, date(2026, 12, 14)), EscalationLevel.NONE)

    def test_one_day_remind(self):
        item = make_item(due_date=date(2026, 12, 13))
        self.assertEqual(evaluate_item(item, date(2026, 12, 14)), EscalationLevel.REMIND_OWNER)

    def test_three_days_cc(self):
        item = make_item(due_date=date(2026, 12, 11))
        self.assertEqual(evaluate_item(item, date(2026, 12, 14)), EscalationLevel.CC_MANAGER)

    def test_seven_days_red(self):
        item = make_item(due_date=date(2026, 12, 7))
        self.assertEqual(evaluate_item(item, date(2026, 12, 14)), EscalationLevel.RED_WEEKLY)

    def test_done_never_escalates(self):
        item = make_item(status=ActionStatus.DONE, due_date=date(2026, 12, 1))
        self.assertEqual(evaluate_item(item, date(2026, 12, 14)), EscalationLevel.NONE)

    def test_no_due_date_never_escalates(self):
        item = make_item(due_date=None)
        self.assertEqual(evaluate_item(item, date(2026, 12, 14)), EscalationLevel.NONE)

    def test_preview_does_not_mutate(self):
        tracker = ActionTracker([make_item()])
        records = EscalationEngine().preview(tracker, date(2026, 12, 14))
        self.assertEqual(len(records), 1)
        self.assertEqual(tracker.get("A001").escalation_log, [])
        self.assertEqual(tracker.get("A001").escalation_level, EscalationLevel.NONE)

    def test_escalate_all_records_audit_trail(self):
        tracker = ActionTracker([make_item()])
        engine = EscalationEngine(managers={"张三": "周经理"})
        records = engine.escalate_all(tracker, date(2026, 12, 14))
        self.assertEqual(len(records), 1)
        item = tracker.get("A001")
        self.assertEqual(item.escalation_level, EscalationLevel.CC_MANAGER)
        self.assertEqual(len(item.escalation_log), 1)
        self.assertIn("周经理", records[0].recipients)

    def test_same_day_rerun_no_duplicate(self):
        tracker = ActionTracker([make_item()])
        engine = EscalationEngine()
        engine.escalate_all(tracker, date(2026, 12, 14))
        again = engine.escalate_all(tracker, date(2026, 12, 14))
        self.assertEqual(again, [])
        self.assertEqual(len(tracker.get("A001").escalation_log), 1)

    def test_next_day_adds_reminder(self):
        tracker = ActionTracker([make_item()])
        engine = EscalationEngine()
        engine.escalate_all(tracker, date(2026, 12, 14))
        records = engine.escalate_all(tracker, date(2026, 12, 15))
        self.assertEqual(len(records), 1)
        self.assertEqual(len(tracker.get("A001").escalation_log), 2)

    def test_level_rise_recorded(self):
        tracker = ActionTracker([make_item(due_date=date(2026, 12, 13))])
        engine = EscalationEngine()
        engine.escalate_all(tracker, date(2026, 12, 14))
        records = engine.escalate_all(tracker, date(2026, 12, 20))
        self.assertEqual(records[0].level, EscalationLevel.RED_WEEKLY)

    def test_completion_clears_level(self):
        tracker = ActionTracker([make_item()])
        engine = EscalationEngine()
        engine.escalate_all(tracker, date(2026, 12, 14))
        tracker.complete("A001", date(2026, 12, 15))
        engine.escalate_all(tracker, date(2026, 12, 16))
        self.assertEqual(tracker.get("A001").escalation_level, EscalationLevel.NONE)

    def test_recipients_cc_without_manager_map(self):
        item = make_item()
        recipients = recipients_for(item, EscalationLevel.CC_MANAGER, {})
        self.assertIn("张三", recipients)
        self.assertTrue(any("上级" in r for r in recipients))

    def test_recipients_remind_owner_only(self):
        recipients = recipients_for(make_item(), EscalationLevel.REMIND_OWNER, {"张三": "周经理"})
        self.assertEqual(recipients, ["张三"])

    def test_message_mentions_overdue_days(self):
        item = make_item()
        message = build_message(item, EscalationLevel.CC_MANAGER, date(2026, 12, 14))
        self.assertIn("5 天", message)
        self.assertIn("A001", message)

    def test_summary_counts(self):
        tracker = ActionTracker([
            make_item("A001", due_date=date(2026, 12, 13)),
            make_item("A002", due_date=date(2026, 12, 1)),
            make_item("A003", due_date=date(2026, 12, 20)),
        ])
        summary = EscalationEngine().summary(tracker, date(2026, 12, 14))
        self.assertEqual(summary["REMIND_OWNER"], 1)
        self.assertEqual(summary["RED_WEEKLY"], 1)
        self.assertEqual(summary["NONE"], 1)

    def test_escalation_list_text_empty(self):
        self.assertIn("No escalations", escalation_list_text([]))

    def test_records_sorted_by_overdue_desc(self):
        tracker = ActionTracker([
            make_item("A001", due_date=date(2026, 12, 13)),
            make_item("A002", due_date=date(2026, 12, 1)),
        ])
        records = EscalationEngine().preview(tracker, date(2026, 12, 14))
        self.assertEqual([r.item_id for r in records], ["A002", "A001"])


if __name__ == "__main__":
    unittest.main()
