"""Monthly evaluation SMS delivery ledger."""
from alembic import op
import sqlalchemy as sa

revision = "c9a61d02b853"
down_revision = "ab4e913d702c"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "monthly_sms_schedules",
        sa.Column("month", sa.Date(), primary_key=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("updated_by", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "monthly_sms_deliveries",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("send_date", sa.Date(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("scope", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("code", sa.String(64)),
        sa.Column("biz_id", sa.String(128)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("month", "send_date", "kind", "user_id", name="uq_monthly_sms_recipient"),
    )


def downgrade():
    op.drop_table("monthly_sms_deliveries")
    op.drop_table("monthly_sms_schedules")
