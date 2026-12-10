"""Extract owner, deadline and task text from action-item sentences.

Supported owner patterns include ``@张三``, ``由张三负责``,
``负责人：张三``, ``Owner: Alice`` and ``assigned to Alice``.
Supported deadlines include absolute dates (``2026-12-20``,
``2026年12月20日``, ``12月20日``) and relative expressions
(``3天内``, ``下周五``, ``本周三``, ``明天``, ``月底``, ``within 5 days``,
``next Friday``) resolved against the meeting date.
"""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

from .models import ActionItem, MeetingMinutes

_ZH_DIGITS = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9, "十": 10}
_ZH_WEEKDAY = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
_EN_WEEKDAY = {
    "monday": 0, "mon": 0, "tuesday": 1, "tue": 1, "wednesday": 2, "wed": 2,
    "thursday": 3, "thu": 3, "friday": 4, "fri": 4, "saturday": 5, "sat": 5,
    "sunday": 6, "sun": 6,
}
_EN_MONTH = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9, "oct": 10,
    "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}


def _zh_number(text: str) -> int | None:
    text = text.strip()
    if text.isdigit():
        return int(text)
    if text in _ZH_DIGITS:
        return _ZH_DIGITS[text]
    if text.startswith("十") and len(text) == 2:
        return 10 + _ZH_DIGITS.get(text[1], 0)
    if text.endswith("十") and len(text) == 2:
        return _ZH_DIGITS.get(text[0], 0) * 10
    if len(text) == 3 and text[1] == "十":
        return _ZH_DIGITS.get(text[0], 0) * 10 + _ZH_DIGITS.get(text[2], 0)
    return None


def week_start(day: date) -> date:
    """Monday of the week containing ``day``."""
    return day - timedelta(days=day.weekday())


def weekday_in_week(day: date, weekday: int, week_offset: int = 0) -> date:
    """Date of ``weekday`` (Mon=0) in the week ``week_offset`` from ``day``."""
    return week_start(day) + timedelta(days=7 * week_offset + weekday)


def month_end(day: date) -> date:
    last = calendar.monthrange(day.year, day.month)[1]
    return date(day.year, day.month, last)


def next_month_end(day: date) -> date:
    year = day.year + (1 if day.month == 12 else 0)
    month = 1 if day.month == 12 else day.month + 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, last)


def _valid_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_deadline(text: str, meeting_date: date | None) -> tuple[date | None, float, str]:
    """Parse a deadline from ``text``.

    Returns ``(due_date, confidence, matched_text)``. Relative
    expressions need ``meeting_date``; without it they return
    ``(None, 0.0, matched)`` so the caller can flag human review.
    """
    if not text:
        return None, 0.0, ""

    # --- absolute: YYYY-MM-DD / YYYY/MM/DD ---
    m = re.search(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", text)
    if m:
        due = _valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if due:
            return due, 0.95, m.group(0)
    # --- absolute: YYYY年M月D日 ---
    m = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)
    if m:
        due = _valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if due:
            return due, 0.95, m.group(0)
    # --- absolute English: Dec 20, 2026 / 20 Dec 2026 ---
    m = re.search(
        r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
        r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+"
        r"(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?",
        text, re.IGNORECASE,
    )
    if m:
        month = _EN_MONTH[m.group(1).lower().rstrip(".")]
        year = int(m.group(3)) if m.group(3) else (meeting_date.year if meeting_date else None)
        if year:
            due = _valid_date(year, month, int(m.group(2)))
            if due:
                return due, 0.9, m.group(0)
    m = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+"
        r"(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
        r"Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
        r"(?:,?\s+(\d{4}))?",
        text, re.IGNORECASE,
    )
    if m:
        month = _EN_MONTH[m.group(2).lower().rstrip(".")]
        year = int(m.group(3)) if m.group(3) else (meeting_date.year if meeting_date else None)
        if year:
            due = _valid_date(year, month, int(m.group(1)))
            if due:
                return due, 0.9, m.group(0)
    # --- M月D日 (meeting year) ---
    m = re.search(r"(?<!\d)(\d{1,2})\s*月\s*(\d{1,2})\s*日", text)
    if m:
        if meeting_date is None:
            return None, 0.0, m.group(0)
        due = _valid_date(meeting_date.year, int(m.group(1)), int(m.group(2)))
        if due:
            return due, 0.85, m.group(0)

    # --- relative expressions need a base date ---
    rel_patterns: list[tuple[re.Pattern[str], str]] = [
        (re.compile(r"(\d+|[零一二两三四五六七八九十]+)\s*天(?:内|后|之内|以内)"), "days"),
        (re.compile(r"(\d+|[零一二两三四五六七八九十]+)\s*周(?:内|后|之内|以内)"), "weeks"),
        (re.compile(r"(?:within|in)\s+(\d+)\s+days?", re.IGNORECASE), "days_en"),
        (re.compile(r"(?:within|in)\s+(\d+)\s+weeks?", re.IGNORECASE), "weeks_en"),
    ]
    for pattern, kind in rel_patterns:
        m = pattern.search(text)
        if m:
            amount = _zh_number(m.group(1)) if not m.group(1).isdigit() else int(m.group(1))
            if amount is None:
                continue
            if meeting_date is None:
                return None, 0.0, m.group(0)
            days = amount * 7 if kind.startswith("weeks") else amount
            return meeting_date + timedelta(days=days), 0.85, m.group(0)

    # Chinese weekday: 本周X / 下周X / 这周X / 周X / 星期X
    m = re.search(r"(下周|下星期|下个星期|本周|这周|本星期|这星期|周|星期)\s*([一二三四五六日天])", text)
    if m:
        if meeting_date is None:
            return None, 0.0, m.group(0)
        offset = 1 if m.group(1).startswith("下") else 0
        return weekday_in_week(meeting_date, _ZH_WEEKDAY[m.group(2)], offset), 0.85, m.group(0)

    # English weekday: next Friday / this Friday / by Friday
    m = re.search(
        r"\b(next|this|by|on)?\s*(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Mon|Tue|Wed|Thu|Fri|Sat|Sun)\b",
        text, re.IGNORECASE,
    )
    if m and (m.group(1) or re.search(r"\b(due|by|before|deadline)\b", text, re.IGNORECASE)):
        if meeting_date is None:
            return None, 0.0, m.group(0)
        weekday = _EN_WEEKDAY[m.group(2).lower()]
        qualifier = (m.group(1) or "").lower()
        if qualifier == "next":
            return weekday_in_week(meeting_date, weekday, 1), 0.85, m.group(0)
        candidate = weekday_in_week(meeting_date, weekday, 0)
        if candidate < meeting_date:
            candidate = weekday_in_week(meeting_date, weekday, 1)
        return candidate, 0.8, m.group(0)

    simple: list[tuple[str, object]] = [
        ("今天", lambda d: d),
        ("今日", lambda d: d),
        ("明天", lambda d: d + timedelta(days=1)),
        ("明日", lambda d: d + timedelta(days=1)),
        ("后天", lambda d: d + timedelta(days=2)),
        ("大后天", lambda d: d + timedelta(days=3)),
        ("本周内", lambda d: weekday_in_week(d, 4, 0)),
        ("本月底", month_end),
        ("月底", month_end),
        ("月末", month_end),
        ("下个月底", next_month_end),
        ("下月", lambda d: next_month_end(d)),
    ]
    for phrase, fn in simple:
        if phrase in text:
            if meeting_date is None:
                return None, 0.0, phrase
            return fn(meeting_date), 0.8, phrase  # type: ignore[operator]
    lowered = text.lower()
    if "tomorrow" in lowered:
        if meeting_date is None:
            return None, 0.0, "tomorrow"
        return meeting_date + timedelta(days=1), 0.8, "tomorrow"
    if "today" in lowered:
        if meeting_date is None:
            return None, 0.0, "today"
        return meeting_date, 0.8, "today"
    if "end of month" in lowered:
        if meeting_date is None:
            return None, 0.0, "end of month"
        return month_end(meeting_date), 0.8, "end of month"
    if "next week" in lowered:
        if meeting_date is None:
            return None, 0.0, "next week"
        return meeting_date + timedelta(days=7), 0.75, "next week"

    return None, 0.0, ""


_EN_NAME = r"[A-Z][a-z]+(?:\s[A-Z][a-z]+)?"
_OWNER_PATTERNS: list[tuple[re.Pattern[str], float]] = [
    (re.compile(r"@([\u4e00-\u9fff]{2,4}|[A-Za-z][A-Za-z0-9_.-]{1,30})"), 0.95),
    (re.compile(r"(?:负责人|责任人|Owner|owner|Assignee|assignee)\s*[:：]\s*([\u4e00-\u9fff]{2,4}|" + _EN_NAME + r")"), 0.95),
    (re.compile(r"由\s*([\u4e00-\u9fff]{2,4}|" + _EN_NAME + r")\s*(?:负责|跟进|牵头|主导)"), 0.9),
    (re.compile(r"([\u4e00-\u9fff]{2,4})\s*(?:负责|跟进|牵头)"), 0.85),
    (re.compile(r"(?:assigned to|assign to|owner is)\s+(" + _EN_NAME + r")", re.IGNORECASE), 0.9),
]

_OWNER_STOPWORDS = {"会议", "项目", "本周", "下周", "明天", "后天", "月底", "大家", "团队", "我们", "需要", "完成", "跟进", "负责", "行动", "待办", "事项", "截止", "之前", "以前", "之后", "以内", "之内"}


def parse_owner(text: str, attendees: list[str] | None = None) -> tuple[str | None, float, str]:
    """Extract an owner name; returns (owner, confidence, matched)."""
    if not text:
        return None, 0.0, ""
    attendees = attendees or []
    for pattern, confidence in _OWNER_PATTERNS:
        m = pattern.search(text)
        if m:
            name = m.group(1).strip().strip("，。,.:：;； ")
            # English names: keep at most two words.
            if re.fullmatch(r"[A-Za-z ._-]+", name):
                name = " ".join(name.split()[:2])
            if name and name not in _OWNER_STOPWORDS and len(name) >= 2:
                if attendees and name in attendees:
                    confidence = min(0.98, confidence + 0.03)
                return name, confidence, m.group(0)
    # Fallback: a known attendee mentioned anywhere in the line.
    for name in attendees:
        if name and name in text:
            return name, 0.65, name
    return None, 0.0, ""


def _clean_task(text: str, owner_match: str, due_match: str) -> str:
    task = text
    if owner_match:
        task = task.replace(owner_match, " ", 1)
    if due_match:
        task = task.replace(due_match, " ", 1)
    # Remove leftover deadline scaffolding.
    task = re.sub(r"(截止(?:日期)?|期限|due(?: date)?|deadline)\s*[:：]?\s*", " ", task, flags=re.IGNORECASE)
    task = re.sub(r"(?:在|于|by|before)\s*(?=，|。|,|;|；|$|\s{2,})", " ", task, flags=re.IGNORECASE)
    task = re.sub(r"^(行动项|待办|TODO|Action item)\s*[:：]\s*", "", task.strip(), flags=re.IGNORECASE)
    # Drop deadline scaffolding left behind: "， 前提交" / "， 完成" etc.
    task = re.sub(r"[\s，,]*前\s*(?:提交|回复|交付|确认|完成)(?=\s*$|[\s，。；;,])", "", task)
    task = re.sub(r"[\s，,]*前\s*(?=给出|提供|输出)", "，", task)
    task = re.sub(r"[\s，,]*前(?=\s*$|[\s，。；;,])", "", task)
    task = re.sub(r"[\s，,]*完成\s*$", "", task)
    task = re.sub(r"\s+", " ", task).strip(" ，。；;,.:：、-")
    # Trim dangling connector words left by removals.
    task = re.sub(r"(负责|牵头|完成前|前)$", "", task).strip(" ，。；;,")
    task = re.sub(r"^(负责|牵头)\s*", "", task).strip()
    task = task.strip(" ，。；;,")
    return task if task else text.strip()


def _parse_project(text: str, topic_heading: str, project_hint: str | None) -> str | None:
    m = re.search(r"(?:项目|Project)\s*[:：]\s*([^\s，。,;；]+)", text, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    m = re.search(r"\[([^\]]{1,40})\]", text)
    if m and not re.fullmatch(r"\s*[xX ]?\s*", m.group(1)):
        return m.group(1).strip()
    if project_hint:
        return project_hint
    heading = (topic_heading or "").strip()
    if heading and heading not in ("未分类", "行动项", "待办") and not any(
        h in heading.lower() for h in ("action", "todo")
    ):
        return heading
    return None


def extract_from_line(
    line: str,
    meeting_date: date | None,
    *,
    attendees: list[str] | None = None,
    topic_heading: str = "",
    project_hint: str | None = None,
    item_id: str = "A001",
) -> ActionItem:
    """Build one :class:`ActionItem` from a single action sentence."""
    owner, owner_conf, owner_match = parse_owner(line, attendees)
    due, due_conf, due_match = parse_deadline(line, meeting_date)
    task = _clean_task(line, owner_match, due_match)
    project = _parse_project(line, topic_heading, project_hint)

    needs_review: list[str] = []
    if owner is None:
        needs_review.append("owner")
    elif owner_conf < 0.7:
        needs_review.append("owner_low_confidence")
    if due is None:
        needs_review.append("due_date")
    elif due_conf < 0.7:
        needs_review.append("due_date_low_confidence")
    if not task or len(task) < 2:
        needs_review.append("task")

    return ActionItem(
        id=item_id,
        task=task,
        owner=owner,
        due_date=due,
        project=project,
        created_date=meeting_date,
        source_line=line,
        source_topic=topic_heading,
        confidence={"owner": owner_conf, "due_date": due_conf, "task": 0.9 if len(task) >= 4 else 0.5},
        needs_review=needs_review,
    )


def extract_action_items(minutes: MeetingMinutes) -> list[ActionItem]:
    """Extract all action items from parsed minutes, ids A001, A002, ..."""
    items: list[ActionItem] = []
    for index, (topic_heading, line) in enumerate(minutes.action_lines, start=1):
        items.append(
            extract_from_line(
                line,
                minutes.meeting_date,
                attendees=minutes.attendees,
                topic_heading=topic_heading,
                project_hint=minutes.project_hint,
                item_id=f"A{index:03d}",
            )
        )
    return items
