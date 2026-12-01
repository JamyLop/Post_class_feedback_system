from datetime import datetime

from sqlalchemy import DateTime, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class FamilyAccessLog(Base):
    __tablename__ = "family_access_logs"
    __table_args__ = (Index("ix_family_access_time", "created_at", "id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    # 留存访问时的身份与显示名，账号更名、删除不改变历史记录。
    actor_id: Mapped[int]
    actor_name: Mapped[str] = mapped_column(String(64))
    actor_role: Mapped[str] = mapped_column(String(16))
    student_id: Mapped[int | None]
    student_name: Mapped[str | None] = mapped_column(String(64))
    event: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
