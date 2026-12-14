"""Raise the default stock of every shared equipment item to 25.

Items still at the old default of 5 become 25; counts an admin already changed are kept.
The mandatory room key is not counted (it is always 1 per booking).
"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

equipment = sa.table("equipment", sa.column("code", sa.String), sa.column("total_quantity", sa.Integer))


def upgrade() -> None:
    op.execute(
        equipment.update()
        .where(equipment.c.total_quantity == 5, equipment.c.code != "DEMO-KEY")
        .values(total_quantity=25)
    )
    with op.batch_alter_table("equipment") as batch:
        batch.alter_column("total_quantity", existing_type=sa.Integer(), existing_nullable=False,
                           server_default="25")


def downgrade() -> None:
    with op.batch_alter_table("equipment") as batch:
        batch.alter_column("total_quantity", existing_type=sa.Integer(), existing_nullable=False,
                           server_default="5")
