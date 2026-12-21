from datetime import date

from sqlalchemy import ARRAY, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin


class MonthlySmsSchedule(TimestampMixin, Base):
    __tablename__ = "monthly_sms_schedules"

    month: Mapped[date] = mapped_column(primary_key=True)
    start_date: Mapped[date]
    updated_by: Mapped[int]


class MonthlyWritingStart(TimestampMixin, Base):
    """每次确认生成一个批次。班级名单固定，通知和补录均按启动月份定位。"""
    __tablename__ = "monthly_writing_starts"

    month: Mapped[date] = mapped_column(primary_key=True)
    scope: Mapped[str] = mapped_column(String(16), primary_key=True)
    batch_no: Mapped[int] = mapped_column(primary_key=True)
    class_ids: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    started_by: Mapped[int]
    first_daily: Mapped[date]


class MonthlySmsDelivery(TimestampMixin, Base):
    """按校历日期、通知类型、账号和批次防重，不保存手机号或评定正文。"""

    __tablename__ = "monthly_sms_deliveries"
    __table_args__ = (
        UniqueConstraint("month", "send_date", "kind", "user_id", "scope", "batch_no", name="uq_monthly_sms_recipient"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    month: Mapped[date]
    send_date: Mapped[date]
    batch_no: Mapped[int] = mapped_column(default=0, server_default="0")
    kind: Mapped[str] = mapped_column(String(16))
    user_id: Mapped[int]
    scope: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    code: Mapped[str | None] = mapped_column(String(64))
    biz_id: Mapped[str | None] = mapped_column(String(128))
