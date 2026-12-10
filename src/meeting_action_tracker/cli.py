"""Command-line interface: parse / track / escalate / weekly."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

from .escalation import EscalationEngine, escalation_list_text
from .extractor import extract_action_items
from .models import ActionStatus
from .parser import read_minutes_file
from .report import render_weekly_markdown, week_bounds, weekly_stats
from .tracker import ActionTracker, InvalidTransitionError, UnknownItemError


def _parse_date_arg(value: str | None) -> date | None:
    if not value:
        return None
    return date.fromisoformat(value)


def _load_tracker(db_path: str) -> ActionTracker:
    path = Path(db_path)
    if not path.exists():
        raise FileNotFoundError(f"database file not found: {db_path}")
    return ActionTracker.load(path)


def cmd_parse(args: argparse.Namespace) -> int:
    minutes = read_minutes_file(args.input, fallback_date=_parse_date_arg(args.date))
    items = extract_action_items(minutes)
    payload = {
        "meeting": minutes.to_dict(),
        "items": [i.to_dict() for i in items],
    }
    if args.format == "text":
        print(f"Title: {minutes.title or '(missing)'}")
        print(f"Date: {minutes.meeting_date.isoformat() if minutes.meeting_date else '(missing)'}")
        print(f"Attendees: {', '.join(minutes.attendees) or '(missing)'}")
        print(f"Action items: {len(items)}")
        for item in items:
            due = item.due_date.isoformat() if item.due_date else "-"
            review = f" [review: {', '.join(item.needs_review)}]" if item.needs_review else ""
            print(f"{item.id} | {item.owner or '-'} | due {due} | {item.task}{review}")
        for warning in minutes.warnings:
            print(f"warning: {warning}")
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.output:
        tracker = ActionTracker(items)
        tracker.save(args.output)
        print(f"Saved {len(items)} items to {args.output}", file=sys.stderr)
    return 0


def cmd_track(args: argparse.Namespace) -> int:
    tracker = _load_tracker(args.db)
    changed = False
    if args.id:
        if args.status:
            tracker.update_status(args.id, ActionStatus.from_value(args.status), _parse_date_arg(args.on))
            changed = True
        if args.owner is not None:
            tracker.assign_owner(args.id, args.owner)
            changed = True
        if args.due is not None:
            tracker.set_due_date(args.id, _parse_date_arg(args.due) if args.due else None)
            changed = True
        if args.project is not None:
            tracker.set_project(args.id, args.project)
            changed = True
        item = tracker.get(args.id)
        print(json.dumps(item.to_dict(), ensure_ascii=False, indent=2))
    if args.list or not args.id:
        as_of = _parse_date_arg(args.on) or date.today()
        rows = tracker.all_items()
        if args.status_filter:
            rows = tracker.by_status(args.status_filter)
        if args.overdue:
            rows = tracker.overdue_items(as_of)
        for item in rows:
            due = item.due_date.isoformat() if item.due_date else "-"
            overdue = item.overdue_days(as_of)
            suffix = f" overdue {overdue}d" if overdue else ""
            print(f"{item.id} [{item.status.value}] {item.owner or '-'} due {due} {item.task}{suffix}")
        print(f"Total: {len(rows)}")
    if changed:
        tracker.save(args.db)
        print(f"Saved to {args.db}", file=sys.stderr)
    return 0


def cmd_escalate(args: argparse.Namespace) -> int:
    tracker = _load_tracker(args.db)
    as_of = _parse_date_arg(args.as_of) or date.today()
    managers: dict[str, str] = {}
    for pair in args.manager or []:
        if "=" in pair:
            owner, manager = pair.split("=", 1)
            managers[owner.strip()] = manager.strip()
    engine = EscalationEngine(managers=managers)
    if args.apply:
        records = engine.escalate_all(tracker, as_of)
        tracker.save(args.db)
    else:
        records = engine.preview(tracker, as_of)
    if args.format == "json":
        print(json.dumps([r.to_dict() for r in records], ensure_ascii=False, indent=2))
    else:
        print(escalation_list_text(records))
    return 0


def cmd_weekly(args: argparse.Namespace) -> int:
    tracker = _load_tracker(args.db)
    if args.week_start and args.week_end:
        start = _parse_date_arg(args.week_start)
        end = _parse_date_arg(args.week_end)
    else:
        anchor = _parse_date_arg(args.week_of) or date.today()
        start, end = week_bounds(anchor)
    assert start is not None and end is not None
    as_of = _parse_date_arg(args.as_of) or end
    items = tracker.all_items()
    if args.format == "json":
        print(json.dumps(weekly_stats(items, start, end, as_of), ensure_ascii=False, indent=2))
    else:
        print(render_weekly_markdown(items, start, end, as_of))
    if args.output:
        Path(args.output).write_text(
            render_weekly_markdown(items, start, end, as_of), encoding="utf-8"
        )
        print(f"Saved weekly report to {args.output}", file=sys.stderr)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="meeting-action-tracker",
        description="Turn meeting minutes into tracked, escalated action items and weekly reports.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_parse = sub.add_parser("parse", help="Parse minutes into action items (JSON)")
    p_parse.add_argument("input", help="Minutes file (.md / .txt)")
    p_parse.add_argument("--date", help="Fallback meeting date YYYY-MM-DD")
    p_parse.add_argument("--format", choices=["json", "text"], default="json")
    p_parse.add_argument("--output", help="Also save items as a tracker DB JSON file")
    p_parse.set_defaults(func=cmd_parse)

    p_track = sub.add_parser("track", help="Update or list tracked action items")
    p_track.add_argument("--db", required=True, help="Tracker DB JSON file")
    p_track.add_argument("--id", help="Item id, e.g. A001")
    p_track.add_argument("--status", help="New status: pending/in_progress/done/cancelled")
    p_track.add_argument("--owner", help="New owner name")
    p_track.add_argument("--due", help="New due date YYYY-MM-DD (empty clears)")
    p_track.add_argument("--project", help="New project name")
    p_track.add_argument("--on", help="Effective date YYYY-MM-DD (default: today)")
    p_track.add_argument("--list", action="store_true", help="List items")
    p_track.add_argument("--status-filter", help="Only list this status")
    p_track.add_argument("--overdue", action="store_true", help="Only list overdue items")
    p_track.set_defaults(func=cmd_track)

    p_esc = sub.add_parser("escalate", help="List (or apply) overdue escalations")
    p_esc.add_argument("--db", required=True, help="Tracker DB JSON file")
    p_esc.add_argument("--as-of", help="Evaluate as of YYYY-MM-DD (default: today)")
    p_esc.add_argument("--manager", action="append", help="owner=manager mapping, repeatable")
    p_esc.add_argument("--apply", action="store_true", help="Persist escalation records")
    p_esc.add_argument("--format", choices=["text", "json"], default="text")
    p_esc.set_defaults(func=cmd_escalate)

    p_week = sub.add_parser("weekly", help="Generate the weekly report")
    p_week.add_argument("--db", required=True, help="Tracker DB JSON file")
    p_week.add_argument("--week-of", help="Any date in the target week YYYY-MM-DD")
    p_week.add_argument("--week-start", help="Explicit week start YYYY-MM-DD")
    p_week.add_argument("--week-end", help="Explicit week end YYYY-MM-DD")
    p_week.add_argument("--as-of", help="Overdue evaluation date (default: week end)")
    p_week.add_argument("--format", choices=["markdown", "json"], default="markdown")
    p_week.add_argument("--output", help="Also write the Markdown report to this file")
    p_week.set_defaults(func=cmd_weekly)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (FileNotFoundError, InvalidTransitionError, UnknownItemError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
