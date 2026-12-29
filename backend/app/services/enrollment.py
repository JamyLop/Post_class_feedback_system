from sqlalchemy.orm import Session

from app.models.class_ import ClassStudent
from app.models.dormitory import DormStay
from app.models.user import ROLE_STUDENT, User


def missing_enrollment_dorms(db: Session, users: list[User]) -> set[int]:
    """只补录首次入班的空白宿舍号。退宿后的空值也归宿舍管理，不能手填覆盖。"""
    missing = {
        u.id for u in users
        if u.role == ROLE_STUDENT and u.residence_type != "day" and not u.dorm_number.strip()
    }
    if not missing:
        return set()
    known = db.query(ClassStudent.student_id).filter(ClassStudent.student_id.in_(missing)).union(
        db.query(DormStay.student_id).filter(DormStay.student_id.in_(missing))
    )
    return missing.difference(sid for sid, in known)
