"""Support 12-hour shifts in monthly line templates."""

import sqlalchemy as sa
from alembic import op

revision = "57fe78a66d05"
down_revision = "87bee01a52bc"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "line_month_template",
        sa.Column("shift_hours", sa.Integer(), server_default="8", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("line_month_template", "shift_hours")
