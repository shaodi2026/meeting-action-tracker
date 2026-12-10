"""Tolerant parser for Markdown / plain-text meeting minutes.

The parser never raises on messy input: missing title, date or
attendees are reported through ``MeetingMinutes.warnings`` and
``missing_fields()`` so callers can ask a human to fill the gaps.
"""

from __future__ import annotations

import re
from datetime import date

from .models import MeetingMinutes, TopicSection

_DATE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"(?P<y>\d{4})[-/](?P<m>\d{1,2})[-/](?P<d>\d{1,2})"),
    re.compile(r"(?P<y>\d{4})\s*年\s*(?P<m>\d{1,2})\s*月\s*(?P<d>\d{1,2})\s*日"),
]

_TITLE_LABEL_RE = re.compile(
    r"^\s*(?:会议主题|会议名称|主题|标题|Title|Meeting)\s*[:：]\s*(.+?)\s*$",
    re.IGNORECASE,
)
_DATE_LABEL_RE = re.compile(
    r"^\s*(?:会议日期|日期|时间|Date|Meeting date)\s*[:：]\s*(.+?)\s*$",
    re.IGNORECASE,
)
_ATTENDEE_LABEL_RE = re.compile(
    r"^\s*(?:参会人|参会人员|参与者|出席|Attendees|Participants|Present)\s*[:：]\s*(.+?)\s*$",
    re.IGNORECASE,
)
_PROJECT_LABEL_RE = re.compile(
    r"^\s*(?:项目|Project)\s*[:：]\s*(.+?)\s*$", re.IGNORECASE
)
_HEADING_RE = re.compile(r"^\s*(#{1,6})\s+(.+?)\s*$")
_NUMBERED_HEADING_RE = re.compile(
    r"^\s*(?:\d+[.、．)]|议题\s*\d+|Topic\s*\d+)\s*[:：]?\s*(.+?)\s*$", re.IGNORECASE
)

_ACTION_HINTS = (
    "行动项",
    "待办",
    "todo",
    "to-do",
    "action item",
    "负责",
    "截止",
    "跟进",
    "落实",
    "完成",
    "@",
    "- [ ]",
    "- [x]",
    "owner",
    "due",
    "assigned",
)

_ACTION_SECTION_HINTS = ("行动项", "待办", "action items", "action", "todo", "后续跟进", "下一步")

_NAME_SPLIT_RE = re.compile(r"[,，、;；/·|]+|\s{2,}")


def parse_date_text(text: str) -> date | None:
    """Extract the first absolute calendar date found in ``text``."""
    if not text:
        return None
    for pattern in _DATE_PATTERNS:
        match = pattern.search(text)
        if match:
            try:
                return date(int(match.group("y")), int(match.group("m")), int(match.group("d")))
            except ValueError:
                continue
    return None


def _split_names(raw: str) -> list[str]:
    cleaned = raw.strip().strip("。.;；")
    if not cleaned:
        return []
    parts = _NAME_SPLIT_RE.split(cleaned)
    names: list[str] = []
    for part in parts:
        name = part.strip().strip("-*•· ").strip()
        # Drop parenthetical role notes like 张三（产品）.
        name = re.sub(r"[（(][^）)]*[）)]", "", name).strip()
        if name and name not in names:
            names.append(name)
    return names


def _is_action_line(line: str) -> bool:
    lowered = line.lower()
    stripped = line.strip()
    if not stripped:
        return False
    if stripped.startswith("- [") or stripped.startswith("* ["):
        return True
    return any(hint in lowered for hint in _ACTION_HINTS)


def _clean_bullet(line: str) -> str:
    text = line.strip()
    text = re.sub(r"^[-*+•·]\s*", "", text)
    text = re.sub(r"^\[\s*[xX ]?\s*\]\s*", "", text)
    text = re.sub(r"^\d+[.、．)]\s*", "", text)
    return text.strip()


def parse_minutes(text: str, fallback_date: date | None = None) -> MeetingMinutes:
    """Parse minutes text into a :class:`MeetingMinutes`.

    Args:
        text: Raw Markdown or plain-text minutes.
        fallback_date: Used when no date can be found in the text; the
            gap is still reported as a warning.
    """
    raw = text or ""
    lines = raw.splitlines()
    title: str | None = None
    meeting_date: date | None = None
    attendees: list[str] = []
    project_hint: str | None = None
    warnings: list[str] = []

    topics: list[TopicSection] = []
    current: TopicSection | None = None

    def ensure_topic(heading: str = "未分类") -> TopicSection:
        nonlocal current
        if current is None:
            current = TopicSection(heading=heading)
            topics.append(current)
        return current

    def start_topic(heading: str) -> TopicSection:
        nonlocal current
        current = TopicSection(heading=heading.strip() or "未分类")
        topics.append(current)
        return current

    paragraph_buffer: list[str] = []

    def flush_paragraph() -> None:
        nonlocal paragraph_buffer
        if paragraph_buffer:
            paragraph = " ".join(p.strip() for p in paragraph_buffer).strip()
            if paragraph:
                ensure_topic().paragraphs.append(paragraph)
            paragraph_buffer = []

    for raw_line in lines:
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            continue

        heading_match = _HEADING_RE.match(line)
        if heading_match:
            flush_paragraph()
            level = len(heading_match.group(1))
            heading_text = heading_match.group(2).strip()
            if level == 1 and title is None:
                title = heading_text
                continue
            start_topic(heading_text)
            continue

        title_match = _TITLE_LABEL_RE.match(line)
        if title_match and title is None:
            flush_paragraph()
            title = title_match.group(1).strip()
            continue

        date_match = _DATE_LABEL_RE.match(line)
        if date_match and meeting_date is None:
            flush_paragraph()
            meeting_date = parse_date_text(date_match.group(1))
            if meeting_date is None:
                warnings.append(f"unparsable date line: {stripped}")
            continue

        attendee_match = _ATTENDEE_LABEL_RE.match(line)
        if attendee_match:
            flush_paragraph()
            for name in _split_names(attendee_match.group(1)):
                if name not in attendees:
                    attendees.append(name)
            continue

        project_match = _PROJECT_LABEL_RE.match(line)
        if project_match and project_hint is None:
            flush_paragraph()
            project_hint = project_match.group(1).strip()
            continue

        numbered = _NUMBERED_HEADING_RE.match(line)
        # Treat short numbered lines as topic headings, long ones as bullets.
        if numbered and len(stripped) <= 40 and not _is_action_line(stripped):
            flush_paragraph()
            start_topic(numbered.group(1).strip())
            continue

        is_bullet = bool(re.match(r"^\s*[-*+•·]\s+", line)) or bool(
            re.match(r"^\s*\d+[.、．)]\s+", line)
        )
        topic = ensure_topic()
        in_action_section = any(
            hint in topic.heading.lower() for hint in _ACTION_SECTION_HINTS
        )
        if is_bullet:
            flush_paragraph()
            cleaned = _clean_bullet(line)
            if not cleaned:
                continue
            if in_action_section or _is_action_line(cleaned):
                topic.action_lines.append(cleaned)
            else:
                topic.paragraphs.append(cleaned)
            continue

        if _is_action_line(stripped) and ("：" in stripped or ":" in stripped or "@" in stripped or "负责" in stripped):
            flush_paragraph()
            # Strip a leading 行动项： label if present.
            cleaned = re.sub(r"^(行动项|待办|Action item)\s*[:：]\s*", "", stripped, flags=re.IGNORECASE)
            topic.action_lines.append(cleaned)
            continue

        paragraph_buffer.append(stripped)

    flush_paragraph()

    if title is None:
        # Fall back to the first non-empty line when it looks like a title.
        for candidate in lines:
            text_line = candidate.strip().lstrip("#").strip()
            if text_line:
                if len(text_line) <= 60:
                    title = text_line
                break

    if meeting_date is None:
        meeting_date = parse_date_text(raw)
    if meeting_date is None and fallback_date is not None:
        meeting_date = fallback_date
        warnings.append("date not found in minutes; fallback date used")

    # Drop completely empty topics.
    topics = [t for t in topics if t.paragraphs or t.action_lines or t.heading != "未分类"]

    minutes = MeetingMinutes(
        title=title,
        meeting_date=meeting_date,
        attendees=attendees,
        topics=topics,
        raw_text=raw,
        warnings=warnings,
        project_hint=project_hint,
    )
    for field_name in minutes.missing_fields():
        warnings.append(f"missing field: {field_name}")
    if not minutes.action_lines:
        warnings.append("no action lines detected")
    return minutes


def read_minutes_file(path: str, fallback_date: date | None = None) -> MeetingMinutes:
    """Read a minutes file (UTF-8, errors replaced) and parse it."""
    with open(path, encoding="utf-8", errors="replace") as handle:
        return parse_minutes(handle.read(), fallback_date=fallback_date)
