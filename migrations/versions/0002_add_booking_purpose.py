from alembic import op
import sqlalchemy as sa


revision = '8073471e0380'
down_revision = '0001'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        'bookings',
        sa.Column('purpose', sa.Text(), server_default='', nullable=False)
    )
    op.add_column(
        'bookings',
        sa.Column('return_note', sa.Text(), nullable=True)
    )
    op.add_column(
        'equipment',
        sa.Column('total_quantity', sa.Integer(), server_default='5', nullable=False)
    )
    op.add_column(
        'booking_items',
        sa.Column('quantity', sa.Integer(), server_default='1', nullable=False)
    )
    op.drop_constraint('ck_bookings_status', 'bookings', type_='check')
    op.create_check_constraint(
        'ck_bookings_status',
        'bookings',
        "status IN ('pending', 'approved', 'rejected', 'expired', 'checked_out', 'returned')",
    )


def downgrade() -> None:
    op.drop_constraint('ck_bookings_status', 'bookings', type_='check')
    op.create_check_constraint(
        'ck_bookings_status',
        'bookings',
        "status IN ('pending', 'approved', 'rejected', 'checked_out', 'returned')",
    )
    op.execute("ALTER TABLE booking_items DROP COLUMN IF EXISTS quantity")
    op.execute("ALTER TABLE equipment DROP COLUMN IF EXISTS total_quantity")
    op.execute("ALTER TABLE bookings DROP COLUMN IF EXISTS return_note")
    op.execute("ALTER TABLE bookings DROP COLUMN IF EXISTS purpose")