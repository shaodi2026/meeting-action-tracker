"""Core data models for meeting-action-tracker.

All models are plain dataclasses built on the standard library only.
They know how to serialise themselves to / from JSON-friendly dicts so
the CLI, tracker persistence and weekly reports share one shape.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Any


class ActionStatus(Enum):
    """Lifecycle states of an action item."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    CANCELLED = "cancelled"

    @property
    def label_zh(self) -> str:
        return {
            ActionStatus.PENDING: "待办",
            ActionStatus.IN_PROGRESS: "进行中",
            ActionStatus.DONE: "已完成",
            ActionStatus.CANCELLED: "已取消",
        }[self]

    @property
    def is_open(self) -> bool:
        return self in (ActionStatus.PENDING, ActionStatus.IN_PROGRESS)

    @property
    def is_closed(self) -> bool:
        return self in (ActionStatus.DONE, ActionStatus.CANCELLED)

    @classmethod
    def from_value(cls, value: str) -> "ActionStatus":
        """Parse a status from English value, enum name or Chinese label."""
        if isinstance(value, ActionStatus):
            return value
        text = str(value).strip()
        lowered = text.lower().replace("-", "_").replace(" ", "_")
        aliases = {
            "pending": cls.PENDING,
            "todo": cls.PENDING,
            "待办": cls.PENDING,
            "in_progress": cls.IN_PROGRESS,
            "inprogress": cls.IN_PROGRESS,
            "doing": cls.IN_PROGRESS,
            "进行中": cls.IN_PROGRESS,
            "done": cls.DONE,
            "completed": cls.DONE,
            "complete": cls.DONE,
            "已完成": cls.DONE,
            "完成": cls.DONE,
            "cancelled": cls.CANCELLED,
            "canceled": cls.CANCELLED,
            "已取消": cls.CANCELLED,
            "取消": cls.CANCELLED,
        }
        if lowered in aliases:
            return aliases[lowered]
        if text in aliases:
            return aliases[text]
        raise ValueError(f"unknown action status: {value!r}")


class EscalationLevel(Enum):
    """Graded escalation levels for overdue items."""

    NONE = 0
    REMIND_OWNER = 1
    CC_MANAGER = 2
    RED_WEEKLY = 3

    @property
    def label_zh(self) -> str:
        return {
            EscalationLevel.NONE: "无升级",
            EscalationLevel.REMIND_OWNER: "提醒负责人",
            EscalationLevel.CC_MANAGER: "抄送上级",
            EscalationLevel.RED_WEEKLY: "标红周报",
        }[self]

    @property
    def action_text(self) -> str:
        return {
            EscalationLevel.NONE: "no action required",
            EscalationLevel.REMIND_OWNER: "remind the owner directly",
            EscalationLevel.CC_MANAGER: "remind the owner and cc their manager",
            EscalationLevel.RED_WEEKLY: "flag in red in the weekly report and cc the manager",
        }[self]


@dataclass
class EscalationRecord:
    """One escalation event, kept on the item for auditability."""

    item_id: str
    level: EscalationLevel
    on_date: date
    overdue_days: int
    message: str
    recipients: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "item_id": self.item_id,
            "level": int(self.level.value),
            "level_name": self.level.name,
            "level_label": self.level.label_zh,
            "on_date": self.on_date.isoformat(),
            "overdue_days": self.overdue_days,
            "message": self.message,
            "recipients": list(self.recipients),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "EscalationRecord":
        return cls(
            item_id=str(data.get("item_id", "")),
            level=EscalationLevel(int(data.get("level", 0))),
            on_date=date.fromisoformat(str(data["on_date"])),
            overdue_days=int(data.get("overdue_days", 0)),
            message=str(data.get("message", "")),
            recipients=[str(x) for x in data.get("recipients", [])],
        )


@dataclass
class ActionItem:
    """A single action item extracted from meeting minutes."""

    id: str
    task: str
    owner: str | None = None
    due_date: date | None = None
    project: str | None = None
    status: ActionStatus = ActionStatus.PENDING
    created_date: date | None = None
    completed_date: date | None = None
    source_line: str = ""
    source_topic: str = ""
    confidence: dict[str, float] = field(default_factory=dict)
    needs_review: list[str] = field(default_factory=list)
    escalation_level: EscalationLevel = EscalationLevel.NONE
    escalation_log: list[EscalationRecord] = field(default_factory=list)

    @property
    def is_open(self) -> bool:
        return self.status.is_open

    @property
    def is_closed(self) -> bool:
        return self.status.is_closed

    def overdue_days(self, as_of: date) -> int:
        """Days past due as of ``as_of``; 0 when not overdue or closed."""
        if not self.is_open or self.due_date is None:
            return 0
        delta = (as_of - self.due_date).days
        return delta if delta > 0 else 0

    def is_overdue(self, as_of: date) -> bool:
        return self.overdue_days(as_of) > 0

    def days_until_due(self, as_of: date) -> int | None:
        if self.due_date is None:
            return None
        return (self.due_date - as_of).days

    def overall_confidence(self) -> float:
        """Mean confidence over tracked fields; 0.0 when nothing tracked."""
        if not self.confidence:
            return 0.0
        values = list(self.confidence.values())
        return round(sum(values) / len(values), 4)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "task": self.task,
            "owner": self.owner,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "project": self.project,
            "status": self.status.value,
            "status_label": self.status.label_zh,
            "created_date": self.created_date.isoformat() if self.created_date else None,
            "completed_date": self.completed_date.isoformat() if self.completed_date else None,
            "source_line": self.source_line,
            "source_topic": self.source_topic,
            "confidence": dict(self.confidence),
            "overall_confidence": self.overall_confidence(),
            "needs_review": list(self.needs_review),
            "escalation_level": int(self.escalation_level.value),
            "escalation_label": self.escalation_level.label_zh,
            "escalation_log": [r.to_dict() for r in self.escalation_log],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ActionItem":
        def _d(key: str) -> date | None:
            v = data.get(key)
            return date.fromisoformat(str(v)) if v else None

        return cls(
            id=str(data.get("id", "")),
            task=str(data.get("task", "")),
            owner=(str(data["owner"]) if data.get("owner") else None),
            due_date=_d("due_date"),
            project=(str(data["project"]) if data.get("project") else None),
            status=ActionStatus.from_value(str(data.get("status", "pending"))),
            created_date=_d("created_date"),
            completed_date=_d("completed_date"),
            source_line=str(data.get("source_line", "")),
            source_topic=str(data.get("source_topic", "")),
            confidence={str(k): float(v) for k, v in dict(data.get("confidence", {})).items()},
            needs_review=[str(x) for x in data.get("needs_review", [])],
            escalation_level=EscalationLevel(int(data.get("escalation_level", 0))),
            escalation_log=[
                EscalationRecord.from_dict(r) for r in data.get("escalation_log", [])
            ],
        )


@dataclass
class TopicSection:
    """One topic / section inside a set of minutes."""

    heading: str
    paragraphs: list[str] = field(default_factory=list)
    action_lines: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "heading": self.heading,
            "paragraphs": list(self.paragraphs),
            "action_lines": list(self.action_lines),
        }


@dataclass
class MeetingMinutes:
    """Parsed meeting minutes with tolerant missing-field reporting."""

    title: str | None
    meeting_date: date | None
    attendees: list[str] = field(default_factory=list)
    topics: list[TopicSection] = field(default_factory=list)
    raw_text: str = ""
    warnings: list[str] = field(default_factory=list)
    project_hint: str | None = None

    @property
    def action_lines(self) -> list[tuple[str, str]]:
        """All (topic_heading, line) action candidates across topics."""
        out: list[tuple[str, str]] = []
        for topic in self.topics:
            for line in topic.action_lines:
                out.append((topic.heading, line))
        return out

    def missing_fields(self) -> list[str]:
        missing: list[str] = []
        if not self.title:
            missing.append("title")
        if self.meeting_date is None:
            missing.append("date")
        if not self.attendees:
            missing.append("attendees")
        if not self.topics:
            missing.append("topics")
        return missing

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "date": self.meeting_date.isoformat() if self.meeting_date else None,
            "attendees": list(self.attendees),
            "topics": [t.to_dict() for t in self.topics],
            "warnings": list(self.warnings),
            "missing_fields": self.missing_fields(),
            "project_hint": self.project_hint,
        }
