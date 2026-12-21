"""Allow the principal to receive multiple group reports on the same day."""
from alembic import op
import sqlalchemy as sa

revision = "fe7b2d619031"
down_revision = "7ca48f0b182e"
branch_labels = None
depends_on = None

TABLE = "monthly_sms_deliveries"
KEY = "uq_monthly_sms_recipient"
COLUMNS = ["month", "send_date", "kind", "user_id"]


def upgrade():
    op.drop_constraint(KEY, TABLE, type_="unique")
    op.create_unique_constraint(KEY, TABLE, [*COLUMNS, "scope"])


def downgrade():
    # 旧约束无法容纳同日同人的多组通报，保留所有流水，禁止静默删除或合并。
    if op.get_bind().scalar(sa.text("""
        SELECT 1 FROM monthly_sms_deliveries
        GROUP BY month, send_date, kind, user_id HAVING count(*) > 1 LIMIT 1
    """)):
        raise RuntimeError("已有同日分组短信流水，无法无损恢复旧版唯一约束")
    op.drop_constraint(KEY, TABLE, type_="unique")
    op.create_unique_constraint(KEY, TABLE, COLUMNS)
