"""Separate room capacity and staff bed labels from student stays."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "eb8470af61c2"
down_revision = "d637ac1b09fe"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("dorm_rooms", sa.Column("staff_beds", JSONB(), nullable=True))
    db = op.get_bind()
    if db.execute(sa.text(
        "SELECT 1 FROM dorm_stays WHERE ended_at IS NULL AND bed NOT BETWEEN 1 AND 4 LIMIT 1"
    )).first():
        raise RuntimeError("请先核对 1 至 4 号床以外的在住记录")
    # 保留导入时单独限制的床号，避免把宿管房开放给学生。
    op.execute("UPDATE dorm_rooms SET capacity = 4 WHERE capacity <> 4")
    op.create_check_constraint("ck_dorm_room_four_beds", "dorm_rooms", "capacity = 4")


def downgrade():
    if op.get_bind().execute(sa.text(
        "SELECT 1 FROM dorm_rooms WHERE staff_beds IS NOT NULL AND staff_beds <> '{}'::jsonb LIMIT 1"
    )).first():
        raise RuntimeError("请先迁出教职工床位，避免降级时丢失名单")
    op.drop_constraint("ck_dorm_room_four_beds", "dorm_rooms", type_="check")
    op.execute("UPDATE dorm_rooms SET capacity = cardinality(bed_numbers) WHERE bed_numbers IS NOT NULL")
    op.drop_column("dorm_rooms", "staff_beds")
