"""Dormitory linked to the existing student directory."""

import sqlalchemy as sa
from alembic import op

revision = "61e8aa2391bf"
down_revision = "2b5d4901a3f6"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "dorm_buildings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=16), nullable=False),
        sa.Column("manager_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["manager_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index(op.f("ix_dorm_buildings_manager_id"), "dorm_buildings", ["manager_id"], unique=False)
    op.create_table(
        "dorm_rooms",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("building_id", sa.Integer(), nullable=False),
        sa.Column("number", sa.String(length=12), nullable=False),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["building_id"],
            ["dorm_buildings.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("building_id", "number", name="uq_dorm_room"),
    )
    op.create_table(
        "dorm_stays",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("student_id", sa.Integer(), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=False),
        sa.Column("bed", sa.Integer(), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["room_id"],
            ["dorm_rooms.id"],
        ),
        sa.ForeignKeyConstraint(
            ["student_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_dorm_stays_room_id"), "dorm_stays", ["room_id"], unique=False)
    op.create_index(op.f("ix_dorm_stays_student_id"), "dorm_stays", ["student_id"], unique=False)
    op.create_index(
        "uq_dorm_current_bed",
        "dorm_stays",
        ["room_id", "bed"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_index(
        "uq_dorm_current_student",
        "dorm_stays",
        ["student_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.create_table(
        "dorm_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("room_id", sa.Integer(), nullable=False),
        sa.Column("stay_id", sa.Integer(), nullable=True),
        sa.Column("actor_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("through", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("note", sa.String(length=300), nullable=False),
        sa.Column("reply", sa.String(length=300), nullable=False),
        sa.Column("handler_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["actor_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["handler_id"],
            ["users.id"],
        ),
        sa.ForeignKeyConstraint(
            ["room_id"],
            ["dorm_rooms.id"],
        ),
        sa.ForeignKeyConstraint(
            ["stay_id"],
            ["dorm_stays.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_dorm_records_day"), "dorm_records", ["day"], unique=False)
    op.create_index(op.f("ix_dorm_records_room_id"), "dorm_records", ["room_id"], unique=False)
    op.create_index(op.f("ix_dorm_records_stay_id"), "dorm_records", ["stay_id"], unique=False)
    op.create_index(
        "uq_dorm_check",
        "dorm_records",
        ["stay_id", "day", "kind"],
        unique=True,
        postgresql_where=sa.text("kind IN ('morning','evening')"),
    )


def downgrade():
    op.drop_index(
        "uq_dorm_check", table_name="dorm_records", postgresql_where=sa.text("kind IN ('morning','evening')")
    )
    op.drop_index(op.f("ix_dorm_records_stay_id"), table_name="dorm_records")
    op.drop_index(op.f("ix_dorm_records_room_id"), table_name="dorm_records")
    op.drop_index(op.f("ix_dorm_records_day"), table_name="dorm_records")
    op.drop_table("dorm_records")
    op.drop_index(
        "uq_dorm_current_student", table_name="dorm_stays", postgresql_where=sa.text("ended_at IS NULL")
    )
    op.drop_index(
        "uq_dorm_current_bed", table_name="dorm_stays", postgresql_where=sa.text("ended_at IS NULL")
    )
    op.drop_index(op.f("ix_dorm_stays_student_id"), table_name="dorm_stays")
    op.drop_index(op.f("ix_dorm_stays_room_id"), table_name="dorm_stays")
    op.drop_table("dorm_stays")
    op.drop_table("dorm_rooms")
    op.drop_index(op.f("ix_dorm_buildings_manager_id"), table_name="dorm_buildings")
    op.drop_table("dorm_buildings")
