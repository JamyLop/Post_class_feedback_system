from datetime import date

from sqlalchemy import String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin


class MonthlySmsSchedule(TimestampMixin, Base):
    __tablename__ = "monthly_sms_schedules"

    month: Mapped[date] = mapped_column(primary_key=True)
    start_date: Mapped[date]
    updated_by: Mapped[int]


class MonthlySmsDelivery(TimestampMixin, Base):
    """按校历日期、通知类型和账号防重，不保存手机号或评定正文。"""

    __tablename__ = "monthly_sms_deliveries"
    __table_args__ = (
        UniqueConstraint("month", "send_date", "kind", "user_id", name="uq_monthly_sms_recipient"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    month: Mapped[date]
    send_date: Mapped[date]
    kind: Mapped[str] = mapped_column(String(16))
    user_id: Mapped[int]
    scope: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    code: Mapped[str | None] = mapped_column(String(64))
    biz_id: Mapped[str | None] = mapped_column(String(128))
