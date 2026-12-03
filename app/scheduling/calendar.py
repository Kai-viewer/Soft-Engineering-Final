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


def day_start(day: date) -> datetime:
    return datetime.combine(day, time.min, TAIPEI)


@dataclass
class Event:
    course: Course
    teacher: str
    room: str
    start_minute: float
    end_minute: float
    segment_offset: float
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
    first_hour, last_hour = 8, 18
    for index, weekday in enumerate(WEEKDAYS):
        day = monday + timedelta(days=index)
        midnight = day_start(day)
        next_day = day_start(day + timedelta(days=1))
        entries = []
        for course, teacher, code, room in rows:
            original_start = local_datetime(course.starts_at)
            start = max(midnight, original_start)
            end = min(next_day, local_datetime(course.ends_at))
            if end <= start:
                continue
            first_minute = (start - midnight).total_seconds() / 60
            last_minute = (end - midnight).total_seconds() / 60
            offset = (start - original_start).total_seconds() / 60
            entries.append(Event(course, teacher, f"{code} {room}", first_minute, last_minute, offset))
            first_hour = min(first_hour, int(first_minute // 60))
            last_hour = max(last_hour, ceil(last_minute / 60))

        entries.sort(key=lambda event: (event.start_minute, event.end_minute, event.course.id))
        layout_events(entries)
        days.append((day, weekday, entries))
    return days, first_hour, min(last_hour, 24)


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
