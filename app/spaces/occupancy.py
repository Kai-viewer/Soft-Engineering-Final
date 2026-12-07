from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.bookings.models import ACTIVE_BOOKING_STATUSES, Booking
from app.scheduling.models import Course
from app.spaces.models import Room


def lock_room(db: Session, room_id: int) -> Room | None:
    # A no-op write serializes occupancy changes both on PostgreSQL and on SQLite.
    return db.scalars(
        update(Room).where(Room.id == room_id).values(active=Room.active).returning(Room),
        execution_options={"populate_existing": True},
    ).one_or_none()


def confirmed_courses(room_id: int, start: datetime, end: datetime):
    return select(Course).where(
        Course.room_id == room_id,
        Course.status == "confirmed",
        Course.starts_at < end,
        Course.ends_at > start,
    )


def has_active_booking(db: Session, room_id: int, start: datetime, end: datetime) -> bool:
    return db.scalar(select(Booking.id).where(
        Booking.room_id == room_id,
        Booking.status.in_(ACTIVE_BOOKING_STATUSES),
        Booking.starts_at < end,
        Booking.ends_at > start,
    ).limit(1)) is not None
