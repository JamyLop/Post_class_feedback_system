"""全校排课、学段排课与教师个人课表。"""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user
from app.core.database import get_db
from app.models.class_ import Class, ClassTeacher
from app.models.period_time import PeriodTime
from app.models.timetable import TimetableEntry
from app.models.user import ROLE_ADMIN, ROLE_DEYU_DIRECTOR, ROLE_SUBJECT_TEACHER, ROLE_TEACHER, User
from app.schemas.timetable import TimetableEntryCreate, TimetableEntryOut, TimetableEntryUpdate
from app.services.supervision_scope import supervisor_stage

router = APIRouter(prefix="/timetables", tags=["timetables"])
_school_roles = (ROLE_ADMIN, ROLE_DEYU_DIRECTOR)
_teacher_roles = (ROLE_TEACHER, ROLE_SUBJECT_TEACHER)


def _scheduler(user: User = Depends(get_current_user)) -> User:
    if user.role not in _school_roles and not supervisor_stage(user):
        raise HTTPException(status_code=403, detail="无权排课")
    return user


def _check_class(db: Session, user: User, class_id: int) -> Class:
    cls = db.get(Class, class_id)
    if cls is None:
        raise HTTPException(status_code=404, detail="班级不存在")
    if user.role not in _school_roles and cls.education_stage != supervisor_stage(user):
        raise HTTPException(status_code=403, detail="仅可编排本学段课程")
    return cls


def _stage_filter(query, stage):
    # 仅课表中存在的班级按导入学段可见，不生成正式班级或授予学生访问权限。
    return query.outerjoin(Class, TimetableEntry.class_id == Class.id).filter(or_(
        Class.education_stage == stage,
        (TimetableEntry.class_id.is_(None)) & (TimetableEntry.source_stage == stage),
    ))


def _check_existing(db, user, entry):
    if entry.class_id is not None:
        _check_class(db, user, entry.class_id)
    elif user.role not in _school_roles and entry.source_stage != supervisor_stage(user):
        raise HTTPException(status_code=403, detail="仅可编排本学段课程")


@router.get("/options")
def schedule_options(db: Session = Depends(get_db), user: User = Depends(_scheduler)):
    # 只返回排课所需的班级和已关联教师，不开放用户管理或全校通讯录。
    query = db.query(Class)
    if stage := supervisor_stage(user):
        query = query.filter(Class.education_stage == stage)
    classes = query.order_by(Class.id).all()
    assigned = {cls.id: {cls.teacher_id} for cls in classes}
    for cid, tid in db.query(ClassTeacher.class_id, ClassTeacher.teacher_id).filter(
        ClassTeacher.class_id.in_(assigned.keys())
    ):
        assigned[cid].add(tid)
    scheduled = db.query(TimetableEntry.teacher_id, TimetableEntry.class_label)
    if stage:
        scheduled = _stage_filter(scheduled, stage)
    pairs = scheduled.distinct().all()
    teacher_ids = set().union(*assigned.values()) | {tid for tid, _ in pairs if tid is not None}
    teachers = db.query(User).filter(
        User.id.in_(teacher_ids), User.role.in_(_teacher_roles), User.status == "active"
    ).order_by(User.name, User.id).all()
    return {
        "class_labels": sorted({label for _, label in pairs if label}),
        "classes": [dict(id=c.id, name=c.name, teacher_ids=sorted(assigned[c.id])) for c in classes],
        "teachers": [dict(id=t.id, name=t.name, subject=t.subject, role=t.role) for t in teachers],
    }


def _out(db: Session, rows: list[TimetableEntry]) -> list[dict]:
    class_names = {item.id: item.name for item in db.query(Class).filter(Class.id.in_({r.class_id for r in rows})).all()} if rows else {}
    teacher_names = {item.id: item.name for item in db.query(User).filter(User.id.in_({r.teacher_id for r in rows if r.teacher_id is not None})).all()} if rows else {}
    period_times = {pt.period: pt for pt in db.query(PeriodTime).all()} if rows else {}
    rows = sorted(rows, key=lambda r: (
        r.weekday, period_times[r.period].start_time if r.period in period_times else "99:99", r.period, r.id
    ))
    return [
        {**TimetableEntryOut.model_validate(row).model_dump(exclude={"class_name", "teacher_name", "start_time", "end_time"}),
         "class_name": class_names.get(row.class_id, row.class_label),
         "teacher_name": teacher_names.get(row.teacher_id, ""),
         "start_time": period_times[row.period].start_time if row.period in period_times else "",
         "end_time": period_times[row.period].end_time if row.period in period_times else ""}
        for row in rows
    ]


def _validate_assignment(db: Session, user: User, class_id: int, teacher_id: int | None) -> None:
    # 自习等安排可不指定教师，仍必须校验班级所属学段。
    cls = _check_class(db, user, class_id)
    if teacher_id is None:
        return
    teacher = db.get(User, teacher_id)
    if teacher is None or teacher.role not in _teacher_roles or teacher.status != "active":
        raise HTTPException(status_code=422, detail="请选择班主任或任课老师")
    # 排课必须落在既有教学关系内，避免把课程误排给无关教师。
    is_assigned = cls.teacher_id == teacher_id or db.query(ClassTeacher.id).filter_by(class_id=class_id, teacher_id=teacher_id).first()
    if not is_assigned:
        raise HTTPException(status_code=422, detail="该教师未分配到此班级，请先维护任课关系")


def _save(db: Session, entry: TimetableEntry) -> TimetableEntry:
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="该班级或教师在此星期和节次已有课程") from exc
    db.refresh(entry)
    return entry


@router.get("", response_model=list[TimetableEntryOut])
def list_timetable(
    entry_id: int | None = Query(default=None),
    class_id: int | None = Query(default=None),
    teacher_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    class_label: str | None = None,
):
    query = db.query(TimetableEntry)
    stage = supervisor_stage(user)
    if stage:
        query = _stage_filter(query, stage)
    elif user.role in _teacher_roles:
        query = query.filter(TimetableEntry.teacher_id == user.id)
    elif user.role not in _school_roles:
        raise HTTPException(status_code=403, detail="无权查看课表")
    if entry_id is not None:
        query = query.filter(TimetableEntry.id == entry_id)
    if class_label:
        query = query.filter(TimetableEntry.class_id.is_(None), TimetableEntry.class_label == class_label)
    if class_id is not None:
        query = query.filter(TimetableEntry.class_id == class_id)
    if teacher_id is not None and (stage or user.role in _school_roles):
        query = query.filter(TimetableEntry.teacher_id == teacher_id)
    return _out(db, query.order_by(TimetableEntry.weekday, TimetableEntry.period, TimetableEntry.id).all())


@router.get("/mine", response_model=list[TimetableEntryOut])
def my_timetable(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if user.role not in _teacher_roles:
        raise HTTPException(status_code=403, detail="仅教师可查看个人课表")
    rows = db.query(TimetableEntry).filter_by(teacher_id=user.id).order_by(TimetableEntry.weekday, TimetableEntry.period).all()
    return _out(db, rows)


@router.post("", response_model=TimetableEntryOut)
def create_timetable_entry(body: TimetableEntryCreate, db: Session = Depends(get_db), user: User = Depends(_scheduler)):
    _validate_assignment(db, user, body.class_id, body.teacher_id)
    entry = TimetableEntry(**body.model_dump())
    db.add(entry)
    return _out(db, [_save(db, entry)])[0]


@router.put("/{entry_id}", response_model=TimetableEntryOut)
def update_timetable_entry(entry_id: int, body: TimetableEntryUpdate, db: Session = Depends(get_db), user: User = Depends(_scheduler)):
    entry = db.get(TimetableEntry, entry_id, with_for_update=True)
    if entry is None:
        raise HTTPException(status_code=404, detail="课程不存在")
    # 调班时原班和目标班都必须在权限内。
    _check_existing(db, user, entry)
    changes = body.model_dump(exclude_unset=True)
    # 省略教师字段保留原安排，显式 null 则解除授课关联。
    if any(value is None and key != "teacher_id" for key, value in changes.items()):
        raise HTTPException(status_code=422, detail="课程字段不能为 null")
    class_id, teacher_id = changes.get("class_id", entry.class_id), changes.get("teacher_id", entry.teacher_id)
    if class_id is None:
        if teacher_id is not None and teacher_id != entry.teacher_id:
            raise HTTPException(status_code=422, detail="请先选择正式班级")
    elif not entry.source_key or (class_id, teacher_id) != (entry.class_id, entry.teacher_id):
        _validate_assignment(db, user, class_id, teacher_id)
        entry.class_label = entry.source_stage = ""
    for field, value in changes.items():
        setattr(entry, field, value)
    return _out(db, [_save(db, entry)])[0]


@router.delete("/{entry_id}")
def delete_timetable_entry(entry_id: int, db: Session = Depends(get_db), user: User = Depends(_scheduler)):
    entry = db.get(TimetableEntry, entry_id, with_for_update=True)
    if entry is None:
        raise HTTPException(status_code=404, detail="课程不存在")
    _check_existing(db, user, entry)
    db.delete(entry)
    db.commit()
    return {"ok": True}
