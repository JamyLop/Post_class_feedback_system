"""Independent monthly writing periods for the three supervisors."""
from alembic import op
import sqlalchemy as sa

revision = "7ca48f0b182e"
down_revision = "c9a61d02b853"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "monthly_writing_starts",
        sa.Column("month", sa.Date(), primary_key=True),
        sa.Column("scope", sa.String(16), primary_key=True),
        sa.Column("started_by", sa.Integer(), nullable=False),
        sa.Column("first_daily", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade():
    op.drop_table("monthly_writing_starts")
