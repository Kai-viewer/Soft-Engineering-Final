"""Delete all College of Education rooms and every record that points to them.

0004 kept rooms that had bookings or courses and only deactivated them. This removes
those rooms completely, together with their bookings, booking items, courses and facilities.
"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

EDUCATION = "教育學院"

rooms = sa.table("rooms", sa.column("id", sa.Integer), sa.column("building", sa.String))
room_facilities = sa.table("room_facilities", sa.column("room_id", sa.Integer))
bookings = sa.table("bookings", sa.column("id", sa.Integer), sa.column("room_id", sa.Integer))
booking_items = sa.table("booking_items", sa.column("booking_id", sa.Integer))
courses = sa.table("courses", sa.column("room_id", sa.Integer))


def upgrade() -> None:
    education = sa.select(rooms.c.id).where(rooms.c.building == EDUCATION)
    education_bookings = sa.select(bookings.c.id).where(bookings.c.room_id.in_(education))
    op.execute(booking_items.delete().where(booking_items.c.booking_id.in_(education_bookings)))
    op.execute(bookings.delete().where(bookings.c.room_id.in_(education)))
    op.execute(courses.delete().where(courses.c.room_id.in_(education)))
    op.execute(room_facilities.delete().where(room_facilities.c.room_id.in_(education)))
    op.execute(rooms.delete().where(rooms.c.building == EDUCATION))


def downgrade() -> None:
    # Deleted rows cannot be restored.
    pass
