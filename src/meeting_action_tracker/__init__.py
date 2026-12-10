"""meeting-action-tracker: minutes -> action items -> escalation -> weekly report."""

from .escalation import EscalationEngine, evaluate_item, level_for_overdue_days
from .extractor import extract_action_items, extract_from_line, parse_deadline, parse_owner
from .models import ActionItem, ActionStatus, EscalationLevel, EscalationRecord, MeetingMinutes
from .parser import parse_minutes, read_minutes_file
from .report import WeeklyReportGenerator, render_weekly_markdown, week_bounds, weekly_stats
from .tracker import ActionTracker, InvalidTransitionError, is_legal_transition

__version__ = "1.0.0"

__all__ = [
    "ActionItem",
    "ActionStatus",
    "ActionTracker",
    "EscalationEngine",
    "EscalationLevel",
    "EscalationRecord",
    "InvalidTransitionError",
    "MeetingMinutes",
    "WeeklyReportGenerator",
    "__version__",
    "evaluate_item",
    "extract_action_items",
    "extract_from_line",
    "is_legal_transition",
    "level_for_overdue_days",
    "parse_deadline",
    "parse_minutes",
    "parse_owner",
    "read_minutes_file",
    "render_weekly_markdown",
    "week_bounds",
    "weekly_stats",
]
