"""Preserve student bed numbers and class labels from dormitory rosters."""
from alembic import op
import sqlalchemy as sa

revision = "80dc739be291"
down_revision = "61e8aa2391bf"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("dorm_rooms", sa.Column("bed_numbers", sa.ARRAY(sa.Integer())))
    op.add_column("dorm_stays", sa.Column("roster_class", sa.String(64)))


def downgrade():
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM dorm_rooms WHERE bed_numbers IS NOT NULL "
        "UNION ALL SELECT 1 FROM dorm_stays WHERE roster_class IS NOT NULL LIMIT 1"
    )).first():
        raise RuntimeError("存在名单导入的床位或班级，请先核对并迁出后再降级")
    op.drop_column("dorm_stays", "roster_class")
    op.drop_column("dorm_rooms", "bed_numbers")
