"""Remove College of Education rooms.

Rooms without bookings or courses are deleted together with their facilities.
Rooms that other records still point to are deactivated instead, so history stays intact.
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

EDUCATION = "教育學院"

rooms = sa.table("rooms", sa.column("id", sa.Integer), sa.column("building", sa.String),
                 sa.column("active", sa.Boolean))
room_facilities = sa.table("room_facilities", sa.column("room_id", sa.Integer))
bookings = sa.table("bookings", sa.column("room_id", sa.Integer))
courses = sa.table("courses", sa.column("room_id", sa.Integer))


def upgrade() -> None:
    education = sa.select(rooms.c.id).where(rooms.c.building == EDUCATION)
    unused = education.where(
        rooms.c.id.not_in(sa.select(bookings.c.room_id)),
        rooms.c.id.not_in(sa.select(courses.c.room_id)),
    )
    op.execute(room_facilities.delete().where(room_facilities.c.room_id.in_(unused)))
    op.execute(rooms.delete().where(rooms.c.id.in_(unused)))
    op.execute(rooms.update().where(rooms.c.building == EDUCATION).values(active=sa.false()))


def downgrade() -> None:
    # Deleted rows cannot be restored; run app.spaces.seed on an older version to re-import them.
    pass
