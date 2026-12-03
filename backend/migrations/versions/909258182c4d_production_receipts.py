"""Store daily warehouse receipts alongside production output."""

import sqlalchemy as sa
from alembic import op

revision = "909258182c4d"
down_revision = "421de5aab183"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "production_output",
        sa.Column("qty_received", sa.Float(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("production_output", "qty_received")
