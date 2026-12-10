"""Performance benchmark: 500 minutes parsed + 10,000-item weekly report.

Run from the repository root:
    PYTHONPATH=src python3 benchmarks/bench.py
"""

from __future__ import annotations

import random
import sys
import time
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from meeting_action_tracker import (  # noqa: E402
    ActionItem,
    ActionStatus,
    EscalationEngine,
    extract_action_items,
    parse_minutes,
    render_weekly_markdown,
    week_bounds,
    weekly_stats,
)
from meeting_action_tracker.tracker import ActionTracker  # noqa: E402

OWNERS = ["张三", "李四", "王五", "赵六", "钱七", "孙八", "周九", "吴十"]
PROJECTS = ["Atlas", "Beta", "Gamma", "Delta", "Echo"]


def make_minutes(index: int, rng: random.Random) -> str:
    meeting = date(2026, 1, 5) + timedelta(days=index % 300)
    lines = [
        f"# 第{index}次产品周会",
        "",
        f"会议日期：{meeting.isoformat()}",
        f"参会人：{'、'.join(OWNERS[:5])}",
        f"项目：{PROJECTS[index % len(PROJECTS)]}",
        "",
        "## 进度",
        "",
        "核心链路稳定，灰度范围继续扩大，监控指标整体向好。",
        "",
        "## 行动项",
        "",
    ]
    for n in range(6):
        owner = rng.choice(OWNERS)
        style = n % 3
        if style == 0:
            due = meeting + timedelta(days=rng.randrange(1, 15))
            lines.append(f"- @{owner} 完成模块{n}的联调报告，{due.isoformat()} 前提交")
        elif style == 1:
            lines.append(f"- 由{owner}负责整理模块{n}的日志，下周三前给出结论")
        else:
            lines.append(f"- {owner}负责更新模块{n}的检查清单，{rng.randrange(1, 10)}天内完成")
    return "\n".join(lines)


def make_items(count: int, rng: random.Random) -> list[ActionItem]:
    items: list[ActionItem] = []
    base = date(2026, 12, 7)
    for n in range(count):
        status = rng.choices(
            [ActionStatus.PENDING, ActionStatus.IN_PROGRESS, ActionStatus.DONE, ActionStatus.CANCELLED],
            weights=[4, 3, 3, 1],
        )[0]
        created = base - timedelta(days=rng.randrange(0, 30))
        due = base + timedelta(days=rng.randrange(-15, 15))
        completed = created + timedelta(days=rng.randrange(0, 10)) if status is ActionStatus.DONE else None
        items.append(ActionItem(
            id=f"A{n + 1:05d}", task=f"行动项{n}", owner=rng.choice(OWNERS),
            project=rng.choice(PROJECTS), status=status,
            created_date=created, due_date=due, completed_date=completed,
        ))
    return items


def main() -> int:
    rng = random.Random(20261210)

    minutes_texts = [make_minutes(i, rng) for i in range(500)]
    start = time.perf_counter()
    parsed_items = 0
    for text in minutes_texts:
        minutes = parse_minutes(text)
        parsed_items += len(extract_action_items(minutes))
    parse_elapsed = time.perf_counter() - start
    print(f"parse: 500 minutes -> {parsed_items} action items in {parse_elapsed:.3f}s "
          f"({500 / parse_elapsed:.1f} minutes/s)")

    items = make_items(10_000, rng)
    tracker = ActionTracker(items)
    week_start, week_end = week_bounds(date(2026, 12, 7))
    as_of = date(2026, 12, 14)

    start = time.perf_counter()
    stats = weekly_stats(items, week_start, week_end, as_of)
    stats_elapsed = time.perf_counter() - start
    print(f"weekly_stats: 10,000 items in {stats_elapsed:.3f}s "
          f"(total={stats['total']}, overdue={stats['overdue_count']})")

    start = time.perf_counter()
    report = render_weekly_markdown(items, week_start, week_end, as_of)
    report_elapsed = time.perf_counter() - start
    print(f"weekly_report: 10,000 items -> {len(report)} chars in {report_elapsed:.3f}s")

    start = time.perf_counter()
    records = EscalationEngine().escalate_all(tracker, as_of)
    esc_elapsed = time.perf_counter() - start
    print(f"escalate: 10,000 items -> {len(records)} escalations in {esc_elapsed:.3f}s")

    total = parse_elapsed + stats_elapsed + report_elapsed + esc_elapsed
    print(f"total: {total:.3f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
