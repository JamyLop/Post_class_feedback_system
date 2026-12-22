"""周课表：以班级、教师和固定周次节次保存常规课程安排。"""

from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin


class TimetableEntry(TimestampMixin, Base):
    __tablename__ = "timetable_entries"
    __table_args__ = (
        UniqueConstraint("class_id", "weekday", "period", "source_key", name="uq_timetable_class_slot"),
        UniqueConstraint("teacher_id", "weekday", "period", "source_key", name="uq_timetable_teacher_slot"),
        CheckConstraint("class_id IS NOT NULL OR (source_key <> '' AND class_label <> '' AND source_stage IN ('初中', '高中'))", name="ck_timetable_class_source"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    # 导入行以原表单元格及分科标识区分。普通排课共用空键，保留原有防重规则。
    source_key: Mapped[str] = mapped_column(String(96), server_default="")
    class_label: Mapped[str] = mapped_column(String(64), server_default="")
    source_stage: Mapped[str] = mapped_column(String(16), server_default="")
    class_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), index=True)
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    subject: Mapped[str] = mapped_column(String(32))
    weekday: Mapped[int] = mapped_column(Integer)
    period: Mapped[int] = mapped_column(Integer)
    classroom: Mapped[str] = mapped_column(String(64), default="")


class LessonObservation(TimestampMixin, Base):
    """以实际听课日期区分每周课次。调课或删课后仍保留当时的授课信息。"""

    __tablename__ = "lesson_observations"
    __table_args__ = (
        UniqueConstraint("observer_id", "entry_id", "lesson_date", name="uq_observation_occurrence"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    observer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    entry_id: Mapped[int | None] = mapped_column(ForeignKey("timetable_entries.id", ondelete="SET NULL"))
    lesson_date: Mapped[date] = mapped_column(Date)
    # 授课账号与学段以登记时为准，后续换老师、调班、删课均不转移评价。
    teacher_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    education_stage: Mapped[str | None] = mapped_column(String(16))
    class_name: Mapped[str] = mapped_column(String(64))
    teacher_name: Mapped[str] = mapped_column(String(64))
    subject: Mapped[str] = mapped_column(String(32))
    classroom: Mapped[str] = mapped_column(String(64))
    period: Mapped[int] = mapped_column(Integer)
    start_time: Mapped[str] = mapped_column(String(5))
    end_time: Mapped[str] = mapped_column(String(5))
    rating: Mapped[int | None] = mapped_column(Integer)
    comment: Mapped[str] = mapped_column(String(2000), default="")
