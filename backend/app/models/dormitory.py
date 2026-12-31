"""住宿只引用学籍和教职工账号。退宿保留原床位与事件归属。"""

from datetime import date, datetime

from sqlalchemy import ARRAY, CheckConstraint, DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin


class DormBuilding(TimestampMixin, Base):
    __tablename__ = "dorm_buildings"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(16), unique=True)
    manager_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)


class DormRoom(TimestampMixin, Base):
    __tablename__ = "dorm_rooms"
    __table_args__ = (
        UniqueConstraint("building_id", "number", name="uq_dorm_room"),
        CheckConstraint("capacity = 4", name="ck_dorm_room_four_beds"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    building_id: Mapped[int] = mapped_column(ForeignKey("dorm_buildings.id"))
    number: Mapped[str] = mapped_column(String(12))
    # 总床位包含预留床。导入名单时不能用可分配床号的数量代替总数。
    capacity: Mapped[int] = mapped_column(default=4)
    # 学生可用床号，NULL 表示全部开放，空数组表示未开放学生床位。
    bed_numbers: Mapped[list[int] | None] = mapped_column(ARRAY(Integer))
    # 原名单是称呼字符串。新分床另存账号和入住标识，不按同名推断身份。
    staff_beds: Mapped[dict[str, str | dict] | None] = mapped_column(JSONB)

    def staff_slots(self):
        for key, entry in (self.staff_beds or {}).items():
            if isinstance(entry, str):
                entry = {"name": entry, "ref": "legacy:" + entry, "staff_id": None}
            yield {"bed": int(key), **entry}

    def student_beds(self) -> list[int]:
        beds = self.bed_numbers if self.bed_numbers is not None else range(1, self.capacity + 1)
        staff = self.staff_beds or {}
        return [n for n in beds if 1 <= n <= self.capacity and str(n) not in staff]


class DormStay(TimestampMixin, Base):
    __tablename__ = "dorm_stays"
    __table_args__ = (
        Index(
            "uq_dorm_current_student", "student_id", unique=True, postgresql_where=text("ended_at IS NULL")
        ),
        Index(
            "uq_dorm_current_bed", "room_id", "bed", unique=True, postgresql_where=text("ended_at IS NULL")
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("dorm_rooms.id"), index=True)
    bed: Mapped[int]
    # 仅供住宿名单展示。权限和学籍仍由正式班级关系决定。
    roster_class: Mapped[str | None] = mapped_column(String(64))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DormRecord(TimestampMixin, Base):
    """午查和晚查分开登记，保留历史早查的唯一约束。卫生按房间登记，其余关联当时的入住记录。"""

    __tablename__ = "dorm_records"
    __table_args__ = (
        Index(
            "uq_dorm_check",
            "stay_id",
            "day",
            "kind",
            unique=True,
            postgresql_where=text("kind IN ('morning','noon','evening')"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("dorm_rooms.id"), index=True)
    stay_id: Mapped[int | None] = mapped_column(ForeignKey("dorm_stays.id"), index=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(16))
    day: Mapped[date] = mapped_column(index=True)
    through: Mapped[date | None]
    status: Mapped[str] = mapped_column(String(16))
    note: Mapped[str] = mapped_column(String(300), default="")
    reply: Mapped[str] = mapped_column(String(300), default="")
    handler_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))

    # NULL 保留旧晚查不追补，空串表示等待班主任补充。
    leave_reason: Mapped[str | None] = mapped_column(String(300))
    # 调宿记录用 stay_id 指向原入住，room_id 和 target_bed 指向目标床位。
    target_bed: Mapped[int | None] = mapped_column(Integer)
