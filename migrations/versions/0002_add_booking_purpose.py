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
    with op.batch_alter_table('bookings') as batch_op:
        batch_op.drop_constraint('ck_bookings_status', type_='check')
        batch_op.create_check_constraint(
            'ck_bookings_status',
            "status IN ('pending', 'approved', 'rejected', 'expired', 'checked_out', 'returned')",
        )


def downgrade() -> None:
    with op.batch_alter_table('bookings') as batch_op:
        batch_op.drop_constraint('ck_bookings_status', type_='check')
        batch_op.create_check_constraint(
            'ck_bookings_status',
            "status IN ('pending', 'approved', 'rejected', 'checked_out', 'returned')",
        )
    op.drop_column("booking_items", "quantity")
    op.drop_column("equipment", "total_quantity")
    op.drop_column("bookings", "return_note")
    op.drop_column("bookings", "purpose")
