"""Action-item tracker with a validated status state machine."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .models import ActionItem, ActionStatus

# Legal transitions. DONE may reopen to IN_PROGRESS; CANCELLED may be
# revived to PENDING. Everything else (including self-transitions and
# DONE->CANCELLED / CANCELLED->DONE) is rejected.
LEGAL_TRANSITIONS: dict[ActionStatus, frozenset[ActionStatus]] = {
    ActionStatus.PENDING: frozenset(
        {ActionStatus.IN_PROGRESS, ActionStatus.DONE, ActionStatus.CANCELLED}
    ),
    ActionStatus.IN_PROGRESS: frozenset(
        {ActionStatus.PENDING, ActionStatus.DONE, ActionStatus.CANCELLED}
    ),
    ActionStatus.DONE: frozenset({ActionStatus.IN_PROGRESS}),
    ActionStatus.CANCELLED: frozenset({ActionStatus.PENDING}),
}


class InvalidTransitionError(ValueError):
    """Raised when a status change violates the state machine."""


class UnknownItemError(KeyError):
    """Raised when an item id is not in the tracker."""


def is_legal_transition(old: ActionStatus, new: ActionStatus) -> bool:
    return new in LEGAL_TRANSITIONS.get(old, frozenset())


class ActionTracker:
    """In-memory collection of action items with JSON persistence."""

    def __init__(self, items: list[ActionItem] | None = None) -> None:
        self._items: dict[str, ActionItem] = {}
        for item in items or []:
            self.add(item)

    def __len__(self) -> int:
        return len(self._items)

    def __iter__(self):
        return iter(self.all_items())

    def __contains__(self, item_id: str) -> bool:
        return item_id in self._items

    # -- CRUD ---------------------------------------------------------
    def add(self, item: ActionItem) -> ActionItem:
        if not item.id:
            item.id = self.next_id()
        if item.id in self._items:
            raise ValueError(f"duplicate item id: {item.id}")
        self._items[item.id] = item
        return item

    def add_many(self, items: list[ActionItem]) -> list[ActionItem]:
        return [self.add(item) for item in items]

    def next_id(self) -> str:
        n = len(self._items) + 1
        while f"A{n:03d}" in self._items:
            n += 1
        return f"A{n:03d}"

    def get(self, item_id: str) -> ActionItem:
        try:
            return self._items[item_id]
        except KeyError:
            raise UnknownItemError(f"unknown item id: {item_id}") from None

    def remove(self, item_id: str) -> ActionItem:
        item = self.get(item_id)
        del self._items[item_id]
        return item

    def all_items(self) -> list[ActionItem]:
        return [self._items[k] for k in sorted(self._items)]

    # -- state machine ------------------------------------------------
    def update_status(
        self, item_id: str, new_status: ActionStatus | str, on_date: date | None = None
    ) -> ActionItem:
        item = self.get(item_id)
        target = ActionStatus.from_value(new_status) if isinstance(new_status, str) else new_status
        if not is_legal_transition(item.status, target):
            raise InvalidTransitionError(
                f"illegal transition {item.status.value} -> {target.value} for {item_id}"
            )
        item.status = target
        if target is ActionStatus.DONE:
            item.completed_date = on_date or date.today()
        elif item.completed_date is not None and target.is_open:
            item.completed_date = None
        return item

    def start(self, item_id: str, on_date: date | None = None) -> ActionItem:
        return self.update_status(item_id, ActionStatus.IN_PROGRESS, on_date)

    def complete(self, item_id: str, on_date: date | None = None) -> ActionItem:
        return self.update_status(item_id, ActionStatus.DONE, on_date)

    def cancel(self, item_id: str, on_date: date | None = None) -> ActionItem:
        return self.update_status(item_id, ActionStatus.CANCELLED, on_date)

    def reopen(self, item_id: str, on_date: date | None = None) -> ActionItem:
        item = self.get(item_id)
        target = ActionStatus.IN_PROGRESS if item.status is ActionStatus.DONE else ActionStatus.PENDING
        return self.update_status(item_id, target, on_date)

    # -- field updates --------------------------------------------------
    def assign_owner(self, item_id: str, owner: str) -> ActionItem:
        item = self.get(item_id)
        item.owner = owner.strip() or None
        item.confidence["owner"] = 1.0 if item.owner else 0.0
        item.needs_review = [r for r in item.needs_review if not r.startswith("owner")]
        if item.owner is None:
            item.needs_review.append("owner")
        return item

    def set_due_date(self, item_id: str, due: date | None) -> ActionItem:
        item = self.get(item_id)
        item.due_date = due
        item.confidence["due_date"] = 1.0 if due else 0.0
        item.needs_review = [r for r in item.needs_review if not r.startswith("due_date")]
        if due is None:
            item.needs_review.append("due_date")
        return item

    def set_project(self, item_id: str, project: str | None) -> ActionItem:
        item = self.get(item_id)
        item.project = project.strip() if project and project.strip() else None
        return item

    # -- queries --------------------------------------------------------
    def by_status(self, status: ActionStatus | str) -> list[ActionItem]:
        target = ActionStatus.from_value(status) if isinstance(status, str) else status
        return [i for i in self.all_items() if i.status is target]

    def by_owner(self, owner: str) -> list[ActionItem]:
        return [i for i in self.all_items() if i.owner == owner]

    def by_project(self, project: str) -> list[ActionItem]:
        return [i for i in self.all_items() if i.project == project]

    def open_items(self) -> list[ActionItem]:
        return [i for i in self.all_items() if i.is_open]

    def closed_items(self) -> list[ActionItem]:
        return [i for i in self.all_items() if i.is_closed]

    def overdue_items(self, as_of: date) -> list[ActionItem]:
        overdue = [i for i in self.all_items() if i.is_overdue(as_of)]
        return sorted(overdue, key=lambda i: (-i.overdue_days(as_of), i.id))

    def due_soon(self, as_of: date, within_days: int = 3) -> list[ActionItem]:
        out: list[ActionItem] = []
        for item in self.all_items():
            delta = item.days_until_due(as_of)
            if item.is_open and delta is not None and 0 <= delta <= within_days:
                out.append(item)
        return sorted(out, key=lambda i: (i.due_date or as_of, i.id))

    def needing_review(self) -> list[ActionItem]:
        return [i for i in self.all_items() if i.needs_review]

    def owners(self) -> list[str]:
        return sorted({i.owner for i in self.all_items() if i.owner})

    def projects(self) -> list[str]:
        return sorted({i.project for i in self.all_items() if i.project})

    def counts_by_status(self) -> dict[str, int]:
        counts = {s.value: 0 for s in ActionStatus}
        for item in self.all_items():
            counts[item.status.value] += 1
        return counts

    def completion_rate(self) -> float:
        """DONE / (total - CANCELLED); 0.0 when the denominator is 0."""
        items = self.all_items()
        denominator = sum(1 for i in items if i.status is not ActionStatus.CANCELLED)
        if denominator == 0:
            return 0.0
        done = sum(1 for i in items if i.status is ActionStatus.DONE)
        return round(done / denominator, 4)

    # -- persistence ----------------------------------------------------
    def to_dict(self) -> dict:
        return {"items": [i.to_dict() for i in self.all_items()]}

    @classmethod
    def from_dict(cls, data: dict) -> "ActionTracker":
        raw_items = data.get("items", data if isinstance(data, list) else [])
        return cls([ActionItem.from_dict(d) for d in raw_items])

    def save(self, path: str | Path) -> None:
        Path(path).write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    @classmethod
    def load(cls, path: str | Path) -> "ActionTracker":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, list):
            data = {"items": data}
        return cls.from_dict(data)
