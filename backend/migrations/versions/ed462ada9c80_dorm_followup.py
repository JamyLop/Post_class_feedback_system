"""Late leave reasons and requests to change beds."""
from alembic import op
import sqlalchemy as sa

revision = "ed462ada9c80"
down_revision = "5fb82a4013de"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("dorm_records", sa.Column("leave_reason", sa.String(300), nullable=True))
    op.add_column("dorm_records", sa.Column("target_bed", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("dorm_records", "target_bed")
    op.drop_column("dorm_records", "leave_reason")
