from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from math import ceil

from sqlalchemy import or_, select
from sqlalchemy.orm import aliased

from app.accounts.models import User
from app.core.web import TAIPEI
from app.scheduling.models import Course
from app.spaces.models import Room

STATUSES = {"requested": "待確認", "confirmed": "已確認"}
WEEKDAYS = ("週一", "週二", "週三", "週四", "週五", "週六", "週日")


def periods_from(codes: str, hour: int, minute: int) -> tuple[tuple[str, int, int], ...]:
    starts = range(hour * 60 + minute, (hour + len(codes)) * 60 + minute, 60)
    return tuple((code, start, start + 50) for code, start in zip(codes, starts, strict=True))


PERIODS = periods_from("xyabcdz", 6, 10) + periods_from("efghijklm", 13, 30)
START_INDEX = {start: index for index, (_, start, _) in enumerate(PERIODS)}
END_INDEX = {end: index for index, (_, _, end) in enumerate(PERIODS)}

course_rows = (
    select(Course, User.display_name, Room.code, Room.name)
    .join(User, Course.teacher_id == User.id)
    .join(Room, Course.room_id == Room.id)
    .order_by(Course.starts_at, Course.id)
)


def local_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(TAIPEI)


def local_value(value: datetime) -> str:
    return local_datetime(value).replace(tzinfo=None).isoformat()


def clock(minute: int) -> str:
    return f"{minute // 60:02d}:{minute % 60:02d}"


def minute_of_day(value: datetime) -> int | None:
    if value.second or value.microsecond:
        return None
    return value.hour * 60 + value.minute


def period_count(start: datetime, end: datetime) -> int:
    start, end = local_datetime(start), local_datetime(end)
    first = START_INDEX.get(minute_of_day(start))
    last = END_INDEX.get(minute_of_day(end))
    if start.date() != end.date() or first is None or last is None or last < first:
        return 0
    return last - first + 1


def moved_end(start: datetime, count: int) -> datetime | None:
    start = local_datetime(start)
    index = START_INDEX.get(minute_of_day(start))
    if index is None or not count or index + count > len(PERIODS):
        return None
    return day_start(start.date()) + timedelta(minutes=PERIODS[index + count - 1][2])


def day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, TAIPEI)


@dataclass
class Event:
    course: Course
    teacher: str
    room: str
    start_minute: float
    end_minute: float
    lane: int = 0
    lanes: int = 1


def layout_events(events: list[Event]) -> None:
    """Give simultaneous events separate columns within each overlap group."""
    group: list[Event] = []
    lane_ends: list[float] = []
    for event in events:
        if lane_ends and event.start_minute >= max(lane_ends):
            for previous in group:
                previous.lanes = len(lane_ends)
            group.clear()
            lane_ends.clear()

        for lane, end in enumerate(lane_ends):
            if end <= event.start_minute:
                lane_ends[lane] = event.end_minute
                event.lane = lane
                break
        else:
            event.lane = len(lane_ends)
            lane_ends.append(event.end_minute)
        group.append(event)

    for event in group:
        event.lanes = len(lane_ends)


def week_layout(monday: date, rows):
    days = []
    first, last = PERIODS[0][1], PERIODS[-1][2]
    for index, weekday in enumerate(WEEKDAYS):
        day = monday + timedelta(days=index)
        midnight = day_start(day)
        next_day = day_start(day + timedelta(days=1))
        entries = []
        for course, teacher, code, room in rows:
            start = max(midnight, local_datetime(course.starts_at))
            end = min(next_day, local_datetime(course.ends_at))
            if end <= start:
                continue
            first_minute = (start - midnight).total_seconds() / 60
            last_minute = (end - midnight).total_seconds() / 60
            entries.append(Event(course, teacher, f"{code} {room}", first_minute, last_minute))
            first = min(first, int(first_minute))
            last = max(last, ceil(last_minute))

        entries.sort(key=lambda event: (event.start_minute, event.end_minute, event.course.id))
        layout_events(entries)
        days.append((day, weekday, entries))
    return days, first, last


def conflicts_query():
    other = aliased(Course)
    return (
        select(Course, other)
        .join(
            other,
            (Course.id < other.id)
            & (Course.starts_at < other.ends_at)
            & (other.starts_at < Course.ends_at)
            & or_(Course.room_id == other.room_id, Course.teacher_id == other.teacher_id),
        )
        .order_by(Course.starts_at, other.starts_at, Course.id, other.id)
    )
