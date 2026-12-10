"""Overdue escalation: graded reminders with an audit trail.

Levels by overdue days for open items:
    0 days        -> NONE
    1-2 days      -> REMIND_OWNER  (提醒负责人)
    3-6 days      -> CC_MANAGER    (抄送上级)
    7+ days       -> RED_WEEKLY    (标红周报)
Closed items and items without a due date never escalate.
"""

from __future__ import annotations

from datetime import date

from .models import ActionItem, EscalationLevel, EscalationRecord
from .tracker import ActionTracker

# (min_overdue_days, level) checked from highest to lowest.
THRESHOLDS: tuple[tuple[int, EscalationLevel], ...] = (
    (7, EscalationLevel.RED_WEEKLY),
    (3, EscalationLevel.CC_MANAGER),
    (1, EscalationLevel.REMIND_OWNER),
)


def level_for_overdue_days(overdue_days: int) -> EscalationLevel:
    """Map overdue days to an escalation level (pure function)."""
    if overdue_days <= 0:
        return EscalationLevel.NONE
    for minimum, level in THRESHOLDS:
        if overdue_days >= minimum:
            return level
    return EscalationLevel.NONE


def evaluate_item(item: ActionItem, as_of: date) -> EscalationLevel:
    if not item.is_open or item.due_date is None:
        return EscalationLevel.NONE
    return level_for_overdue_days(item.overdue_days(as_of))


def build_message(item: ActionItem, level: EscalationLevel, as_of: date) -> str:
    overdue = item.overdue_days(as_of)
    owner = item.owner or "未指定负责人"
    due = item.due_date.isoformat() if item.due_date else "未设置"
    if level is EscalationLevel.REMIND_OWNER:
        return f"提醒：行动项 {item.id}「{item.task}」已逾期 {overdue} 天（截止 {due}），请 {owner} 尽快处理。"
    if level is EscalationLevel.CC_MANAGER:
        return f"升级：行动项 {item.id}「{item.task}」已逾期 {overdue} 天（截止 {due}），已抄送 {owner} 的上级，请确认新的完成时间。"
    if level is EscalationLevel.RED_WEEKLY:
        return f"标红：行动项 {item.id}「{item.task}」已逾期 {overdue} 天（截止 {due}），将标红进入周报并抄送上级，请 {owner} 立即处理。"
    return f"行动项 {item.id}「{item.task}」未逾期，无需升级。"


def recipients_for(
    item: ActionItem, level: EscalationLevel, managers: dict[str, str] | None = None
) -> list[str]:
    recipients: list[str] = []
    if item.owner:
        recipients.append(item.owner)
    if level in (EscalationLevel.CC_MANAGER, EscalationLevel.RED_WEEKLY):
        manager = (managers or {}).get(item.owner or "")
        if manager and manager not in recipients:
            recipients.append(manager)
        elif not manager:
            recipients.append("上级（待指定）")
    return recipients


class EscalationEngine:
    """Applies escalation levels to a tracker, recording each event."""

    def __init__(self, managers: dict[str, str] | None = None) -> None:
        self.managers = dict(managers or {})

    def evaluate(self, item: ActionItem, as_of: date) -> EscalationLevel:
        return evaluate_item(item, as_of)

    def preview(self, tracker: ActionTracker, as_of: date) -> list[EscalationRecord]:
        """Records that *would* be created, without mutating items."""
        records: list[EscalationRecord] = []
        for item in tracker.all_items():
            level = evaluate_item(item, as_of)
            if level is EscalationLevel.NONE:
                continue
            records.append(
                EscalationRecord(
                    item_id=item.id,
                    level=level,
                    on_date=as_of,
                    overdue_days=item.overdue_days(as_of),
                    message=build_message(item, level, as_of),
                    recipients=recipients_for(item, level, self.managers),
                )
            )
        return sorted(records, key=lambda r: (-r.overdue_days, r.item_id))

    def escalate_all(self, tracker: ActionTracker, as_of: date) -> list[EscalationRecord]:
        """Apply escalations, append audit records, return new records.

        A record is appended only when the level rises above the
        item's current level, or when the same level is reached on a
        later date than the last record (daily reminder trail).
        """
        created: list[EscalationRecord] = []
        for item in tracker.all_items():
            level = evaluate_item(item, as_of)
            if level is EscalationLevel.NONE:
                item.escalation_level = EscalationLevel.NONE
                continue
            last = item.escalation_log[-1] if item.escalation_log else None
            should_record = (
                level.value > item.escalation_level.value
                or last is None
                or (level is item.escalation_level and last.on_date < as_of)
            )
            item.escalation_level = level
            if should_record:
                record = EscalationRecord(
                    item_id=item.id,
                    level=level,
                    on_date=as_of,
                    overdue_days=item.overdue_days(as_of),
                    message=build_message(item, level, as_of),
                    recipients=recipients_for(item, level, self.managers),
                )
                item.escalation_log.append(record)
                created.append(record)
        return sorted(created, key=lambda r: (-r.overdue_days, r.item_id))

    def summary(self, tracker: ActionTracker, as_of: date) -> dict[str, int]:
        counts = {level.name: 0 for level in EscalationLevel}
        for item in tracker.all_items():
            counts[evaluate_item(item, as_of).name] += 1
        return counts


def escalation_list_text(records: list[EscalationRecord]) -> str:
    """Plain-text escalation list, one record per block."""
    if not records:
        return "No escalations. All open items are within their deadlines."
    lines: list[str] = []
    for record in records:
        lines.append(
            f"[{record.level.label_zh}] {record.item_id} overdue {record.overdue_days}d "
            f"-> {', '.join(record.recipients) or '-'}"
        )
        lines.append(f"  {record.message}")
    return "\n".join(lines)
