"""入班与住宿工作台共用分床事务，提交由调用方负责。"""
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.dormitory import DormBuilding, DormRoom, DormStay
from app.models.student_case import CaseStudentProfile, StudentCase
from app.models.user import ROLE_TEACHER, USER_STATUS_ACTIVE, User
from app.services.class_transfer_service import current_head_student_ids
from app.services.student_case_service import audit


def available_rooms(db: Session):
    taken = {(rid, bed) for rid, bed in db.query(DormStay.room_id, DormStay.bed).filter_by(ended_at=None)}
    result = []
    for room, building in db.query(DormRoom, DormBuilding).join(DormBuilding).order_by(DormBuilding.name, DormRoom.number):
        free = [n for n in room.student_beds() if (room.id, n) not in taken]
        if free:
            result.append({"id": room.id, "name": f"{building.name} {room.number}", "free": free})
    return result


def check_target(db, room_id, bed):
    room = db.query(DormRoom).filter_by(id=room_id).with_for_update().first()
    if not room or bed not in room.student_beds():
        raise HTTPException(422, "床位无效")
    if db.query(DormStay.id).filter_by(room_id=room_id, bed=bed, ended_at=None).first():
        raise HTTPException(409, "床位已被占用，请重新选择")
    return room


def sync_profiles(db, student):
    db.query(CaseStudentProfile).filter(
        CaseStudentProfile.student_case_id.in_(db.query(StudentCase.id).filter_by(student_id=student.id))
    ).update({"dorm_number": student.dorm_number}, synchronize_session=False)


def assign_at_enrollment(db, user, student, residence):
    if residence.room_id is None:
        return
    db.flush()
    if user.role != ROLE_TEACHER or not db.query(User.id).filter(
        User.id == student.id, User.id.in_(current_head_student_ids(db, user))
    ).first():
        raise HTTPException(403, "仅限本班班主任分床")
    if student.status != USER_STATUS_ACTIVE or db.query(DormStay.id).filter_by(
        student_id=student.id, ended_at=None
    ).first():
        raise HTTPException(409, "学生已入住或学籍不可用")
    room = check_target(db, residence.room_id, residence.bed)
    student.residence_type = "boarding"
    student.dorm_number = f"{db.get(DormBuilding, room.building_id).name} {room.number}"
    stay = DormStay(student_id=student.id, room_id=room.id, bed=residence.bed)
    db.add(stay)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "床位已变化，请重新选择") from exc
    sync_profiles(db, student)
    audit(db, user.id, "dorm.move", stay.__tablename__, stay.id, detail={"from": None})
