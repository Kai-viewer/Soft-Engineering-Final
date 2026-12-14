from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

ACTIVE_BOOKING_STATUSES = ("pending", "approved", "checked_out")
DEFAULT_EQUIPMENT_QUANTITY = 25  # 每項共用設備預設的總庫存數量


class Equipment(Base):
    __tablename__ = "equipment"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    total_quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=DEFAULT_EQUIPMENT_QUANTITY,
        server_default=str(DEFAULT_EQUIPMENT_QUANTITY),
    )


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint(
            "ends_at > starts_at",
            name="ck_bookings_interval",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'expired', 'checked_out', 'returned')",
            name="ck_bookings_status",
        ),
        Index("ix_bookings_room_starts", "room_id", "starts_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)

    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"))
    requester_id: Mapped[int] = mapped_column(
        ForeignKey("users.id"),
        index=True,
    )

    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    status: Mapped[str] = mapped_column(
        String(16),
        server_default="pending",
    )

    purpose: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        server_default="",
    )

    review_note: Mapped[str | None] = mapped_column(Text)
    return_note: Mapped[str | None] = mapped_column(Text)

    reviewed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    checked_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    returned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BookingItem(Base):
    __tablename__ = "booking_items"

    booking_id: Mapped[int] = mapped_column(
        ForeignKey("bookings.id", ondelete="CASCADE"),
        primary_key=True,
    )

    equipment_id: Mapped[int] = mapped_column(
        ForeignKey("equipment.id"),
        primary_key=True,
    )

    quantity: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
