"""Freeze selected classes per monthly writing batch."""
from alembic import op
import sqlalchemy as sa

revision = "36f814d2a17b"
down_revision = "c8b51214ae36"
branch_labels = None
depends_on = None

STARTS = "monthly_writing_starts"
DELIVERIES = "monthly_sms_deliveries"
KEY = "uq_monthly_sms_recipient"
COLUMNS = ["month", "send_date", "kind", "user_id", "scope"]


def upgrade():
    op.add_column(STARTS, sa.Column("batch_no", sa.Integer(), nullable=False, server_default="1"))
    op.add_column(STARTS, sa.Column("class_ids", sa.ARRAY(sa.Integer())))
    # 仅将已有的全组启动固定为当时可见班级，后续新建的班不会自动加入。
    op.execute("""
        UPDATE monthly_writing_starts s SET class_ids = ARRAY(
            SELECT id FROM classes WHERE s.scope = '德育' OR education_stage || '学科' = s.scope ORDER BY id
        )
    """)
    op.alter_column(STARTS, "class_ids", nullable=False)
    op.alter_column(STARTS, "batch_no", server_default=None)
    op.drop_constraint(STARTS + "_pkey", STARTS, type_="primary")
    op.create_primary_key(STARTS + "_pkey", STARTS, ["month", "scope", "batch_no"])
    op.add_column(DELIVERIES, sa.Column("batch_no", sa.Integer(), nullable=False, server_default="0"))
    op.execute("""
        UPDATE monthly_sms_deliveries d SET batch_no = 1 WHERE kind IN ('daily', 'summary')
        AND EXISTS (SELECT 1 FROM monthly_writing_starts s WHERE s.month = d.month AND s.scope = d.scope)
    """)
    op.drop_constraint(KEY, DELIVERIES, type_="unique")
    op.create_unique_constraint(KEY, DELIVERIES, [*COLUMNS, "batch_no"])


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM monthly_writing_starts LIMIT 1")):
        raise RuntimeError("已有班级批次，回退会将填写范围扩大到整个组，已阻止回退")
    op.drop_constraint(KEY, DELIVERIES, type_="unique")
    op.create_unique_constraint(KEY, DELIVERIES, COLUMNS)
    op.drop_column(DELIVERIES, "batch_no")
    op.drop_constraint(STARTS + "_pkey", STARTS, type_="primary")
    op.create_primary_key(STARTS + "_pkey", STARTS, ["month", "scope"])
    op.drop_column(STARTS, "batch_no")
    op.drop_column(STARTS, "class_ids")
