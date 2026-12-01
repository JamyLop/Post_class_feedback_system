"""Record family portal logins and reads."""
from alembic import op
import sqlalchemy as sa

revision = "ab4e913d702c"
down_revision = "e3f4a5b6c7d8"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "family_access_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_id", sa.Integer(), nullable=False),
        sa.Column("actor_name", sa.String(64), nullable=False),
        sa.Column("actor_role", sa.String(16), nullable=False),
        sa.Column("student_id", sa.Integer()),
        sa.Column("student_name", sa.String(64)),
        sa.Column("event", sa.String(16), nullable=False),
        sa.Column("content", sa.String(128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_family_access_time", "family_access_logs", ["created_at", "id"])


def downgrade():
    op.drop_table("family_access_logs")
