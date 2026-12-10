"""End-to-end demo: parse -> track -> escalate -> weekly report.

Run from the repository root:
    PYTHONPATH=src python3 examples/demo.py
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from meeting_action_tracker import (  # noqa: E402
    ActionStatus,
    ActionTracker,
    EscalationEngine,
    extract_action_items,
    read_minutes_file,
    render_weekly_markdown,
    week_bounds,
)


def main() -> int:
    sample = Path(__file__).resolve().parent / "sample_minutes.md"
    minutes = read_minutes_file(str(sample))
    print(f"Title: {minutes.title}")
    print(f"Date: {minutes.meeting_date}")
    print(f"Attendees: {', '.join(minutes.attendees)}")
    print(f"Topics: {[t.heading for t in minutes.topics]}")
    print()

    items = extract_action_items(minutes)
    print(f"Extracted {len(items)} action items:")
    for item in items:
        due = item.due_date.isoformat() if item.due_date else "-"
        review = f" review={item.needs_review}" if item.needs_review else ""
        print(f"  {item.id} owner={item.owner or '-'} due={due} task={item.task}{review}")
    print()

    tracker = ActionTracker(items)
    tracker.update_status("A001", ActionStatus.DONE, date(2026, 12, 9))
    tracker.update_status("A005", ActionStatus.IN_PROGRESS, date(2026, 12, 8))
    tracker.assign_owner("A006", "张三")
    tracker.set_due_date("A006", date(2026, 12, 11))
    print(f"Tracker: {len(tracker)} items, completion={tracker.completion_rate():.1%}")
    print(f"Counts: {tracker.counts_by_status()}")
    print()

    as_of = date(2026, 12, 14)
    engine = EscalationEngine(managers={"李四": "周经理", "王五": "周经理"})
    records = engine.escalate_all(tracker, as_of)
    print(f"Escalations as of {as_of.isoformat()}: {len(records)}")
    for record in records:
        print(f"  [{record.level.label_zh}] {record.item_id} overdue {record.overdue_days}d -> {', '.join(record.recipients)}")
    print()

    start, end = week_bounds(date(2026, 12, 7))
    print(render_weekly_markdown(tracker.all_items(), start, end, as_of))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
