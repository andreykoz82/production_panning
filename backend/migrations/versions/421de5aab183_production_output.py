"""Store dated production output for plan-versus-actual analysis."""

import sqlalchemy as sa
from alembic import op

revision = "421de5aab183"
down_revision = "c30185e70a22"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "production_output",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "snapshot_id", sa.Integer(), sa.ForeignKey("import_snapshot.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("production_date", sa.Date(), nullable=False),
        sa.Column("line_group", sa.String(100), nullable=True),
        sa.Column("qty_done", sa.Float(), nullable=False),
    )
    op.create_index("ix_production_output_snapshot_id", "production_output", ["snapshot_id"])


def downgrade() -> None:
    op.drop_table("production_output")
