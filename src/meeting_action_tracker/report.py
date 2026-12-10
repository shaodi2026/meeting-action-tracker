"""Weekly report generation: per-person / per-project summaries."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from .escalation import evaluate_item
from .extractor import week_start
from .models import ActionItem, ActionStatus, EscalationLevel
from .tracker import ActionTracker

UNASSIGNED = "未指定"
NO_PROJECT = "未分类项目"


def week_bounds(any_day: date) -> tuple[date, date]:
    """(Monday, Sunday) of the week containing ``any_day``."""
    start = week_start(any_day)
    return start, start + timedelta(days=6)


def _rate(done: int, total: int, cancelled: int) -> float:
    denominator = total - cancelled
    if denominator <= 0:
        return 0.0
    return round(done / denominator, 4)


def _group_stats(items: list[ActionItem], key_fn, as_of: date) -> dict[str, dict]:
    groups: dict[str, list[ActionItem]] = defaultdict(list)
    for item in items:
        groups[key_fn(item)].append(item)
    out: dict[str, dict] = {}
    for name in sorted(groups):
        members = groups[name]
        total = len(members)
        done = sum(1 for i in members if i.status is ActionStatus.DONE)
        cancelled = sum(1 for i in members if i.status is ActionStatus.CANCELLED)
        open_count = sum(1 for i in members if i.is_open)
        overdue = sum(1 for i in members if i.is_overdue(as_of))
        out[name] = {
            "total": total,
            "done": done,
            "cancelled": cancelled,
            "open": open_count,
            "overdue": overdue,
            "completion_rate": _rate(done, total, cancelled),
        }
    return out


def weekly_stats(
    items: list[ActionItem], week_start_date: date, week_end_date: date, as_of: date | None = None
) -> dict:
    """Compute weekly statistics over ``items`` for [start, end]."""
    as_of = as_of or week_end_date
    total = len(items)
    done = sum(1 for i in items if i.status is ActionStatus.DONE)
    cancelled = sum(1 for i in items if i.status is ActionStatus.CANCELLED)
    open_count = sum(1 for i in items if i.is_open)
    overdue_items = sorted(
        [i for i in items if i.is_overdue(as_of)],
        key=lambda i: (-i.overdue_days(as_of), i.id),
    )
    new_items = [
        i for i in items
        if i.created_date is not None and week_start_date <= i.created_date <= week_end_date
    ]
    closed_items = [
        i for i in items
        if i.completed_date is not None and week_start_date <= i.completed_date <= week_end_date
    ]
    red_items = [
        i for i in overdue_items if evaluate_item(i, as_of) is EscalationLevel.RED_WEEKLY
    ]
    return {
        "week_start": week_start_date.isoformat(),
        "week_end": week_end_date.isoformat(),
        "as_of": as_of.isoformat(),
        "total": total,
        "done": done,
        "cancelled": cancelled,
        "open": open_count,
        "overdue_count": len(overdue_items),
        "completion_rate": _rate(done, total, cancelled),
        "new_count": len(new_items),
        "closed_count": len(closed_items),
        "red_count": len(red_items),
        "by_person": _group_stats(items, lambda i: i.owner or UNASSIGNED, as_of),
        "by_project": _group_stats(items, lambda i: i.project or NO_PROJECT, as_of),
        "overdue": [
            {
                "id": i.id,
                "task": i.task,
                "owner": i.owner,
                "project": i.project,
                "due_date": i.due_date.isoformat() if i.due_date else None,
                "overdue_days": i.overdue_days(as_of),
                "escalation": evaluate_item(i, as_of).label_zh,
            }
            for i in overdue_items
        ],
        "new_items": [i.id for i in sorted(new_items, key=lambda x: x.id)],
        "closed_items": [i.id for i in sorted(closed_items, key=lambda x: x.id)],
        "red_items": [i.id for i in red_items],
    }


def _pct(rate: float) -> str:
    return f"{rate * 100:.1f}%"


def _item_line(item: ActionItem, as_of: date) -> str:
    due = item.due_date.isoformat() if item.due_date else "未设置"
    owner = item.owner or UNASSIGNED
    project = item.project or NO_PROJECT
    return f"- {item.id} [{item.status.label_zh}] {item.task}（负责人：{owner}，项目：{project}，截止：{due}）"


def render_weekly_markdown(
    items: list[ActionItem], week_start_date: date, week_end_date: date, as_of: date | None = None
) -> str:
    """Render the weekly report as Markdown."""
    as_of = as_of or week_end_date
    stats = weekly_stats(items, week_start_date, week_end_date, as_of)
    by_id = {i.id: i for i in items}
    lines: list[str] = []
    lines.append(f"# 会议行动项周报（{stats['week_start']} 至 {stats['week_end']}）")
    lines.append("")
    lines.append("## 总览")
    lines.append("")
    lines.append(f"- 行动项总数：{stats['total']}")
    lines.append(f"- 已完成：{stats['done']}，完成率：{_pct(stats['completion_rate'])}")
    lines.append(f"- 进行中/待办：{stats['open']}，已取消：{stats['cancelled']}")
    lines.append(f"- 逾期：{stats['overdue_count']} 项（其中标红 {stats['red_count']} 项）")
    lines.append(f"- 本周新增：{stats['new_count']} 项，本周关闭：{stats['closed_count']} 项")
    lines.append("")
    lines.append("## 按人汇总")
    lines.append("")
    lines.append("| 负责人 | 总数 | 已完成 | 完成率 | 未关闭 | 逾期 |")
    lines.append("|---|---|---|---|---|---|")
    if stats["by_person"]:
        for name, s in stats["by_person"].items():
            lines.append(
                f"| {name} | {s['total']} | {s['done']} | {_pct(s['completion_rate'])} | {s['open']} | {s['overdue']} |"
            )
    else:
        lines.append("| - | 0 | 0 | 0.0% | 0 | 0 |")
    lines.append("")
    lines.append("## 按项目汇总")
    lines.append("")
    lines.append("| 项目 | 总数 | 已完成 | 完成率 | 未关闭 | 逾期 |")
    lines.append("|---|---|---|---|---|---|")
    if stats["by_project"]:
        for name, s in stats["by_project"].items():
            lines.append(
                f"| {name} | {s['total']} | {s['done']} | {_pct(s['completion_rate'])} | {s['open']} | {s['overdue']} |"
            )
    else:
        lines.append("| - | 0 | 0 | 0.0% | 0 | 0 |")
    lines.append("")
    lines.append("## 逾期清单")
    lines.append("")
    if stats["overdue"]:
        lines.append("| ID | 任务 | 负责人 | 项目 | 截止 | 逾期天数 | 升级 |")
        lines.append("|---|---|---|---|---|---|---|")
        for entry in stats["overdue"]:
            marker = "🔴 " if entry["escalation"] == EscalationLevel.RED_WEEKLY.label_zh else ""
            lines.append(
                f"| {marker}{entry['id']} | {entry['task']} | {entry['owner'] or UNASSIGNED} | "
                f"{entry['project'] or NO_PROJECT} | {entry['due_date'] or '未设置'} | "
                f"{entry['overdue_days']} | {entry['escalation']} |"
            )
    else:
        lines.append("本周无逾期行动项。")
    lines.append("")
    lines.append("## 本周新增")
    lines.append("")
    if stats["new_items"]:
        for item_id in stats["new_items"]:
            lines.append(_item_line(by_id[item_id], as_of))
    else:
        lines.append("本周无新增行动项。")
    lines.append("")
    lines.append("## 本周关闭")
    lines.append("")
    if stats["closed_items"]:
        for item_id in stats["closed_items"]:
            lines.append(_item_line(by_id[item_id], as_of))
    else:
        lines.append("本周无关闭行动项。")
    lines.append("")
    return "\n".join(lines)


class WeeklyReportGenerator:
    """Convenience wrapper bound to a tracker."""

    def __init__(self, tracker: ActionTracker) -> None:
        self.tracker = tracker

    def stats(self, any_day: date, as_of: date | None = None) -> dict:
        start, end = week_bounds(any_day)
        return weekly_stats(self.tracker.all_items(), start, end, as_of or end)

    def markdown(self, any_day: date, as_of: date | None = None) -> str:
        start, end = week_bounds(any_day)
        return render_weekly_markdown(self.tracker.all_items(), start, end, as_of or end)
