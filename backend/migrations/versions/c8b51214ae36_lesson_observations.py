"""校长听课和课堂评价。"""
from alembic import op
import sqlalchemy as sa

revision = "c8b51214ae36"
down_revision = "fe7b2d619031"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "lesson_observations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("observer_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("entry_id", sa.Integer(), sa.ForeignKey("timetable_entries.id", ondelete="SET NULL")),
        sa.Column("lesson_date", sa.Date(), nullable=False),
        sa.Column("class_name", sa.String(64), nullable=False),
        sa.Column("teacher_name", sa.String(64), nullable=False),
        sa.Column("subject", sa.String(32), nullable=False),
        sa.Column("classroom", sa.String(64), nullable=False),
        sa.Column("period", sa.Integer(), nullable=False),
        sa.Column("start_time", sa.String(5), nullable=False),
        sa.Column("end_time", sa.String(5), nullable=False),
        sa.Column("rating", sa.Integer()),
        sa.Column("comment", sa.String(2000), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("observer_id", "entry_id", "lesson_date", name="uq_observation_occurrence"),
    )


def downgrade():
    op.drop_table("lesson_observations")
