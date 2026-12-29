from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import TimestampMixin
from app.core.database import Base

# 系统角色与状态常量
# 校长 = admin（系统管理员/督查最高权限），德育主任 = deyu_director（审核班主任方案），班主任 = teacher，咨询老师 = consultant，任课老师 = subject_teacher，家长/学生只读
ROLE_ADMIN = "admin"
ROLE_TEACHER = "teacher"
ROLE_DEYU_DIRECTOR = "deyu_director"
ROLE_STUDENT = "student"
ROLE_PARENT = "parent"
ROLE_CONSULTANT = "consultant"
ROLE_SUBJECT_TEACHER = "subject_teacher"
ROLE_DORM = "dorm_manager"
ROLES = [ROLE_ADMIN, ROLE_DORM, ROLE_TEACHER, ROLE_DEYU_DIRECTOR, ROLE_STUDENT, ROLE_PARENT, ROLE_CONSULTANT, ROLE_SUBJECT_TEACHER]

# 中文标签（用于前端展示与管理台统计）
ROLE_LABELS = {
    ROLE_DORM: "宿管老师",
    ROLE_ADMIN: "校长",
    ROLE_TEACHER: "班主任",
    ROLE_DEYU_DIRECTOR: "德育主任",
    ROLE_STUDENT: "学生",
    ROLE_PARENT: "家长",
    ROLE_CONSULTANT: "咨询老师",
    ROLE_SUBJECT_TEACHER: "任课老师",
}

USER_STATUS_ACTIVE = "active"
USER_STATUS_DISABLED = "disabled"


class User(TimestampMixin, Base):
    """用户表：管理员、教师、学生和家长账号，含 bcrypt 密码哈希。"""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(128))
    name: Mapped[str] = mapped_column(String(64))
    role: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), default=USER_STATUS_ACTIVE)
    # 学生档案扩展（班主任新建学生时录入，无需手动维护账号）
    gender: Mapped[str] = mapped_column(String(16), default="", server_default="")
    ethnicity: Mapped[str] = mapped_column(String(32), default="", server_default="")
    source_school: Mapped[str] = mapped_column(String(128), default="", server_default="")
    grade: Mapped[str] = mapped_column(String(32), default="", server_default="")
    # 生源渠道（学生自带属性，咨询老师关联表仅展示）
    channel: Mapped[str] = mapped_column(String(64), default="", server_default="")
    # 空值表示未登记，不能将历史空宿舍号推断为走读。
    residence_type: Mapped[str | None] = mapped_column(String(16))
    dorm_number: Mapped[str] = mapped_column(String(32), default="", server_default="")
    # 任课老师教授学科（注册时填写）
    subject: Mapped[str] = mapped_column(String(32), default="", server_default="")
    # 主管是任课老师的附加身份，不替换原任课角色和班级关系。
    supervisor_stage: Mapped[str] = mapped_column(String(16), default="", server_default="")
