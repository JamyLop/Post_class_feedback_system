"""听课安排仅本人可见，提交后的评价按授课账号及学段共享，只允许原校长修改。"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.auth.deps import require_roles
from app.core.database import get_db
from app.models.class_ import Class
from app.models.period_time import PeriodTime
from app.models.timetable import LessonObservation, TimetableEntry
from app.models.user import ROLE_ADMIN, ROLE_SUBJECT_TEACHER, ROLE_TEACHER, User
from app.schemas.timetable import LessonEvaluation, ObservationCreate, ObservationOut
from app.services.class_transfer_service import SCHOOL_TZ
from app.services.supervision_scope import supervisor_stage

router = APIRouter(prefix="/lesson-observations", tags=["lesson-observations"])
_principal = require_roles([ROLE_ADMIN])
_reader = require_roles([ROLE_ADMIN, ROLE_SUBJECT_TEACHER, ROLE_TEACHER])


def _out(record: LessonObservation, observer_name: str, user: User) -> ObservationOut:
    return ObservationOut(
        **{field: getattr(record, field) for field in ObservationOut.model_fields
           if field not in {"observer_name", "can_edit"}},
        observer_name=observer_name,
        can_edit=user.role == ROLE_ADMIN and record.observer_id == user.id,
    )


def _owned(db: Session, user: User, record_id: int) -> LessonObservation:
    record = db.query(LessonObservation).filter_by(
        id=record_id, observer_id=user.id
    ).with_for_update().first()
    if not record:
        raise HTTPException(status_code=404, detail="听课记录不存在")
    return record


@router.get("", response_model=list[ObservationOut])
def list_observations(db: Session = Depends(get_db), user: User = Depends(_reader)):
    query = db.query(LessonObservation, User.name).join(User, LessonObservation.observer_id == User.id)
    submitted = LessonObservation.comment != ""
    if user.role == ROLE_ADMIN:
        query = query.filter(or_(LessonObservation.observer_id == user.id, submitted))
    else:
        # 主管可能跨学段授课，叠加本人任课范围，不扩大至另一学段的其他教师。
        scope = LessonObservation.teacher_id == user.id
        if stage := supervisor_stage(user):
            scope = or_(scope, LessonObservation.education_stage == stage)
        query = query.filter(submitted, scope)
    rows = query.order_by(
        LessonObservation.lesson_date.desc(), LessonObservation.period, LessonObservation.id.desc()
    ).all()
    return [_out(record, name, user) for record, name in rows]


@router.post("", response_model=ObservationOut)
def plan_observation(body: ObservationCreate, db: Session = Depends(get_db), user: User = Depends(_principal)):
    # 同一课程的重复点击串行处理，不覆盖已保存的评价。
    entry = db.get(TimetableEntry, body.entry_id, with_for_update=True)
    if not entry:
        raise HTTPException(status_code=404, detail="课程不存在，请刷新课表")
    if entry.teacher_id is None:
        raise HTTPException(status_code=422, detail="未指定授课教师，无法登记听课")
    if entry.weekday != body.lesson_date.isoweekday():
        raise HTTPException(status_code=422, detail="听课日期与课程星期不符")
    record = db.query(LessonObservation).filter_by(
        observer_id=user.id, entry_id=entry.id, lesson_date=body.lesson_date
    ).first()
    if record:
        return _out(record, user.name, user)
    times = db.query(PeriodTime).filter_by(period=entry.period).first()
    cls = db.get(Class, entry.class_id) if entry.class_id is not None else None
    record = LessonObservation(
        observer_id=user.id, entry_id=entry.id, lesson_date=body.lesson_date,
        class_name=cls.name if cls else entry.class_label,
        education_stage=cls.education_stage if cls else entry.source_stage, teacher_id=entry.teacher_id,
        teacher_name=db.get(User, entry.teacher_id).name,
        subject=entry.subject, classroom=entry.classroom, period=entry.period,
        start_time=times.start_time if times else "", end_time=times.end_time if times else "",
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return _out(record, user.name, user)


@router.put("/{record_id}", response_model=ObservationOut)
def evaluate(record_id: int, body: LessonEvaluation, db: Session = Depends(get_db), user: User = Depends(_principal)):
    record = _owned(db, user, record_id)
    if record.lesson_date > datetime.now(SCHOOL_TZ).date():
        raise HTTPException(status_code=422, detail="听课当天起可填写课堂评价")
    record.rating = body.rating
    record.comment = body.comment
    db.commit()
    db.refresh(record)
    return _out(record, user.name, user)


@router.delete("/{record_id}")
def cancel_observation(record_id: int, db: Session = Depends(get_db), user: User = Depends(_principal)):
    record = _owned(db, user, record_id)
    if record.comment:
        raise HTTPException(status_code=409, detail="已评价的听课记录不能取消")
    db.delete(record)
    db.commit()
    return {"ok": True}
