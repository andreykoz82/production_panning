"""Store user-defined line capacity, crew and minimum batch."""

import sqlalchemy as sa
from alembic import op

revision = "87bee01a52bc"
down_revision = "3378fb429104"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "line_settings",
        sa.Column("line_code", sa.String(30), primary_key=True),
        sa.Column("capacity", sa.Float(), nullable=False),
        sa.Column("setters", sa.Integer(), nullable=False),
        sa.Column("workers", sa.Integer(), nullable=False),
        sa.Column("min_batch_override", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("line_settings")
