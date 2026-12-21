"""保留原表的并行分科、跨班授课和仅用于排课的班名。"""
from alembic import op
import sqlalchemy as sa

revision = "1ad4f672be31"
down_revision = "8b41f1d50a6c"
branch_labels = None
depends_on = None
table = "timetable_entries"


def _slots(imported):
    for kind in ("class", "teacher"):
        name = f"uq_timetable_{kind}_slot"
        op.drop_constraint(name, table, type_="unique")
        columns = [kind + "_id", "weekday", "period"]
        op.create_unique_constraint(name, table, columns + (["source_key"] if imported else []))


def upgrade():
    for name, width in (("source_key", 96), ("class_label", 64), ("source_stage", 16)):
        op.add_column(table, sa.Column(name, sa.String(width), nullable=False, server_default=""))
    op.alter_column(table, "class_id", nullable=True)
    op.create_check_constraint("ck_timetable_class_source", table,
        "class_id IS NOT NULL OR (source_key <> '' AND class_label <> '' AND source_stage IN ('初中', '高中'))")
    _slots(True)


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM timetable_entries WHERE source_key <> '' LIMIT 1")).first():
        raise RuntimeError("仍有原表排课，请先还原导入前备份")
    _slots(False)
    op.drop_constraint("ck_timetable_class_source", table, type_="check")
    op.alter_column(table, "class_id", nullable=False)
    for name in ("source_key", "class_label", "source_stage"):
        op.drop_column(table, name)
