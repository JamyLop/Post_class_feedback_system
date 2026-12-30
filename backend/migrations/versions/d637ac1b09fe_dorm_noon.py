"""Ensure one check per stay, date and shift, including noon."""

import sqlalchemy as sa
from alembic import op

revision = "d637ac1b09fe"
down_revision = "ed462ada9c80"
branch_labels = None
depends_on = None


def _replace_check_index(predicate):
    op.drop_index("uq_dorm_check", table_name="dorm_records")
    op.create_index(
        "uq_dorm_check",
        "dorm_records",
        ["stay_id", "day", "kind"],
        unique=True,
        postgresql_where=sa.text(predicate),
    )


def upgrade():
    _replace_check_index("kind IN ('morning','noon','evening')")


def downgrade():
    _replace_check_index("kind IN ('morning','evening')")
