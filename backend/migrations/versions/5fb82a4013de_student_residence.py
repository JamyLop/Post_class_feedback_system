"""Distinguish day students from boarding students at enrollment."""
from alembic import op
import sqlalchemy as sa

revision = "5fb82a4013de"
down_revision = "80dc739be291"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("residence_type", sa.String(16), nullable=True))
    # 历史手填宿舍号可能已过期，只按正式在住记录回填。
    op.execute("""
        UPDATE users SET residence_type = 'boarding'
        WHERE role = 'student' AND EXISTS (
            SELECT 1 FROM dorm_stays WHERE student_id = users.id AND ended_at IS NULL
        )
    """)


def downgrade():
    op.drop_column("users", "residence_type")
