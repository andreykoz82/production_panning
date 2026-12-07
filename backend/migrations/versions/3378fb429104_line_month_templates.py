"""Store a separate line template for each month."""

import sqlalchemy as sa
from alembic import op

revision = "3378fb429104"
down_revision = "909258182c4d"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "line_month_template",
        sa.Column("line_code", sa.String(30), primary_key=True),
        sa.Column("month", sa.Date(), primary_key=True),
        sa.Column("mode", sa.String(10), nullable=False),
        sa.Column("shifts", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("line_month_template")
