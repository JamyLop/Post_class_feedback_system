"""保存听课时的授课账号与学段，用于共享已提交的评价。"""
from alembic import op
import sqlalchemy as sa

revision = "8b41f1d50a6c"
down_revision = "36f814d2a17b"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("lesson_observations", sa.Column("teacher_id", sa.Integer()))
    op.add_column("lesson_observations", sa.Column("education_stage", sa.String(16)))
    op.create_foreign_key("fk_observation_teacher", "lesson_observations", "users",
                          ["teacher_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_lesson_observations_teacher_id", "lesson_observations", ["teacher_id"])
    # 旧记录不按姓名推测归属。原课表或班级有过变更时保留校长可见范围。
    op.execute("""
        UPDATE lesson_observations AS o
        SET teacher_id = t.teacher_id, education_stage = c.education_stage
        FROM timetable_entries AS t
        JOIN classes AS c ON c.id = t.class_id
        JOIN users AS u ON u.id = t.teacher_id
        WHERE o.entry_id = t.id AND t.updated_at <= o.created_at AND c.updated_at <= o.created_at
          AND o.teacher_name = u.name AND o.class_name = c.name
          AND o.subject = t.subject AND o.period = t.period
    """)


def downgrade():
    op.drop_index("ix_lesson_observations_teacher_id", table_name="lesson_observations")
    op.drop_constraint("fk_observation_teacher", "lesson_observations", type_="foreignkey")
    op.drop_column("lesson_observations", "education_stage")
    op.drop_column("lesson_observations", "teacher_id")
