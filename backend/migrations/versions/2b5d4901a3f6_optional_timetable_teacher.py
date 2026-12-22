"""周课表允许无授课教师的自习和其他课程。"""
from alembic import op
import sqlalchemy as sa

revision = "2b5d4901a3f6"
down_revision = "1ad4f672be31"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("timetable_entries", "teacher_id", existing_type=sa.Integer(), nullable=True)


def downgrade():
    if op.get_bind().execute(sa.text("SELECT 1 FROM timetable_entries WHERE teacher_id IS NULL LIMIT 1")).first():
        raise RuntimeError("仍有未指定授课教师的课程，请先处理后再降级")
    op.alter_column("timetable_entries", "teacher_id", existing_type=sa.Integer(), nullable=False)
