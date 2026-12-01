"""家长端访问流水。只记录账号、查阅对象和栏目，不复制档案正文。"""

import re

from sqlalchemy.orm import Session

from app.models.family_access import FamilyAccessLog
from app.models.user import ROLE_PARENT, ROLE_STUDENT, User


def _display_name(name):
    # 历史账号可用手机号作为姓名。
    return re.sub(r"(?<!\d)(1\d{2})\d{4}(\d{4})(?!\d)", r"\1****\2", name)


def record_family_access(db: Session, user: User, event: str, content: str, *,
                         student_id=None, student_name=None, commit=True):
    if user.role not in (ROLE_PARENT, ROLE_STUDENT):
        return
    if user.role == ROLE_STUDENT:
        student_id, student_name = user.id, user.name
    db.add(FamilyAccessLog(
        actor_id=user.id, actor_name=_display_name(user.name), actor_role=user.role,
        student_id=student_id, student_name=_display_name(student_name) if student_name else None,
        event=event, content=content,
    ))
    if commit:
        db.commit()


def record_family_list(db, user, rows, offset, content):
    # 翻页只是同一次栏目加载的后续请求。仅用权限过滤后的实际结果归属学生。
    if offset or not rows or user.role not in (ROLE_PARENT, ROLE_STUDENT):
        return
    students = {row["student_id"]: row["student_name"] for row in rows}
    for student_id, name in students.items():
        record_family_access(db, user, "view", content, student_id=student_id,
                             student_name=name, commit=False)
    db.commit()
