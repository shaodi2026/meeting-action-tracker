import itertools
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from meeting_action_tracker.models import ActionItem, ActionStatus
from meeting_action_tracker.tracker import (
    ActionTracker,
    InvalidTransitionError,
    UnknownItemError,
    is_legal_transition,
)

# Independent reference of the expected state machine.
EXPECTED_LEGAL = {
    ("pending", "in_progress"), ("pending", "done"), ("pending", "cancelled"),
    ("in_progress", "pending"), ("in_progress", "done"), ("in_progress", "cancelled"),
    ("done", "in_progress"),
    ("cancelled", "pending"),
}


def make_item(item_id="A001", **kwargs):
    kwargs.setdefault("task", "做事")
    kwargs.setdefault("created_date", date(2026, 12, 7))
    return ActionItem(id=item_id, **kwargs)


class TestStateMachineOracle(unittest.TestCase):
    def test_all_transition_pairs_against_reference(self):
        for old, new in itertools.product(ActionStatus, ActionStatus):
            expected = (old.value, new.value) in EXPECTED_LEGAL
            self.assertEqual(is_legal_transition(old, new), expected, f"{old}->{new}")

    def test_tracker_enforces_reference(self):
        for old, new in itertools.product(ActionStatus, ActionStatus):
            tracker = ActionTracker([make_item(status=old)])
            if (old.value, new.value) in EXPECTED_LEGAL:
                tracker.update_status("A001", new, date(2026, 12, 8))
                self.assertEqual(tracker.get("A001").status, new)
            else:
                with self.assertRaises(InvalidTransitionError):
                    tracker.update_status("A001", new, date(2026, 12, 8))


class TestTrackerBasics(unittest.TestCase):
    def test_add_and_get(self):
        tracker = ActionTracker()
        tracker.add(make_item())
        self.assertEqual(len(tracker), 1)
        self.assertIn("A001", tracker)

    def test_duplicate_id_rejected(self):
        tracker = ActionTracker([make_item()])
        with self.assertRaises(ValueError):
            tracker.add(make_item())

    def test_unknown_id(self):
        with self.assertRaises(UnknownItemError):
            ActionTracker().get("A999")

    def test_next_id(self):
        tracker = ActionTracker([make_item("A001"), make_item("A002")])
        self.assertEqual(tracker.next_id(), "A003")

    def test_complete_sets_completed_date(self):
        tracker = ActionTracker([make_item()])
        tracker.complete("A001", date(2026, 12, 9))
        item = tracker.get("A001")
        self.assertEqual(item.status, ActionStatus.DONE)
        self.assertEqual(item.completed_date, date(2026, 12, 9))

    def test_reopen_clears_completed_date(self):
        tracker = ActionTracker([make_item()])
        tracker.complete("A001", date(2026, 12, 9))
        tracker.reopen("A001", date(2026, 12, 10))
        self.assertEqual(tracker.get("A001").status, ActionStatus.IN_PROGRESS)
        self.assertIsNone(tracker.get("A001").completed_date)

    def test_cancel_and_revive(self):
        tracker = ActionTracker([make_item()])
        tracker.cancel("A001")
        tracker.reopen("A001")
        self.assertEqual(tracker.get("A001").status, ActionStatus.PENDING)

    def test_status_from_chinese(self):
        tracker = ActionTracker([make_item()])
        tracker.update_status("A001", "进行中", date(2026, 12, 8))
        self.assertEqual(tracker.get("A001").status, ActionStatus.IN_PROGRESS)

    def test_assign_owner_clears_review(self):
        item = make_item(needs_review=["owner", "due_date"])
        tracker = ActionTracker([item])
        tracker.assign_owner("A001", "张三")
        self.assertEqual(tracker.get("A001").owner, "张三")
        self.assertNotIn("owner", tracker.get("A001").needs_review)
        self.assertIn("due_date", tracker.get("A001").needs_review)

    def test_set_due_date_clears_review(self):
        tracker = ActionTracker([make_item(needs_review=["due_date"])])
        tracker.set_due_date("A001", date(2026, 12, 20))
        self.assertEqual(tracker.get("A001").due_date, date(2026, 12, 20))
        self.assertEqual(tracker.get("A001").needs_review, [])

    def test_queries(self):
        tracker = ActionTracker([
            make_item("A001", owner="张三", project="Atlas", due_date=date(2026, 12, 9)),
            make_item("A002", owner="李四", project="Atlas", due_date=date(2026, 12, 20)),
            make_item("A003", owner="张三", project="Beta", status=ActionStatus.DONE),
        ])
        self.assertEqual(len(tracker.by_owner("张三")), 2)
        self.assertEqual(len(tracker.by_project("Atlas")), 2)
        self.assertEqual(len(tracker.open_items()), 2)
        self.assertEqual(len(tracker.closed_items()), 1)
        self.assertEqual(tracker.owners(), ["张三", "李四"])
        self.assertEqual(tracker.projects(), ["Atlas", "Beta"])

    def test_overdue_and_due_soon(self):
        tracker = ActionTracker([
            make_item("A001", due_date=date(2026, 12, 9)),
            make_item("A002", due_date=date(2026, 12, 15)),
            make_item("A003", due_date=date(2026, 12, 9), status=ActionStatus.DONE),
        ])
        as_of = date(2026, 12, 14)
        self.assertEqual([i.id for i in tracker.overdue_items(as_of)], ["A001"])
        self.assertEqual([i.id for i in tracker.due_soon(as_of, 3)], ["A002"])

    def test_completion_rate_excludes_cancelled(self):
        tracker = ActionTracker([
            make_item("A001", status=ActionStatus.DONE),
            make_item("A002", status=ActionStatus.PENDING),
            make_item("A003", status=ActionStatus.CANCELLED),
        ])
        self.assertEqual(tracker.completion_rate(), 0.5)

    def test_completion_rate_empty(self):
        self.assertEqual(ActionTracker().completion_rate(), 0.0)

    def test_counts_by_status(self):
        tracker = ActionTracker([make_item("A001"), make_item("A002", status=ActionStatus.DONE)])
        counts = tracker.counts_by_status()
        self.assertEqual(counts["pending"], 1)
        self.assertEqual(counts["done"], 1)

    def test_remove(self):
        tracker = ActionTracker([make_item()])
        tracker.remove("A001")
        self.assertEqual(len(tracker), 0)

    def test_json_round_trip(self):
        tracker = ActionTracker([
            make_item("A001", owner="张三", due_date=date(2026, 12, 9), project="Atlas"),
        ])
        tracker.complete("A001", date(2026, 12, 9))
        restored = ActionTracker.from_dict(json.loads(json.dumps(tracker.to_dict())))
        item = restored.get("A001")
        self.assertEqual(item.owner, "张三")
        self.assertEqual(item.status, ActionStatus.DONE)
        self.assertEqual(item.completed_date, date(2026, 12, 9))

    def test_save_load_file(self):
        tracker = ActionTracker([make_item("A001", owner="李四")])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "db.json"
            tracker.save(path)
            loaded = ActionTracker.load(path)
        self.assertEqual(loaded.get("A001").owner, "李四")

    def test_status_aliases(self):
        self.assertEqual(ActionStatus.from_value("done"), ActionStatus.DONE)
        self.assertEqual(ActionStatus.from_value("已完成"), ActionStatus.DONE)
        self.assertEqual(ActionStatus.from_value("todo"), ActionStatus.PENDING)
        with self.assertRaises(ValueError):
            ActionStatus.from_value("bogus")


if __name__ == "__main__":
    unittest.main()
