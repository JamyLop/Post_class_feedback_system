"""管理员控制台接口：系统概览 / 邀请码管理 / 用户删除。"""

import secrets
import string
from datetime import date, datetime, time
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import require_roles
from app.core.database import get_db
from app.core.pagination import MAX_LIMIT
from app.models.family_access import FamilyAccessLog
from app.models.monthly_sms import MonthlySmsSchedule
from app.services.monthly_sms_schedule import lock_month, schedule_info
from app.models.class_ import Class, ClassTeacher, StudentGuardian, StudentConsultant
from app.models.invite import (
    INVITE_STATUS_ACTIVE,
    INVITE_STATUS_DISABLED,
    InviteCode,
)
from app.models.user import (
    ROLE_ADMIN,
    ROLE_CONSULTANT,
    ROLE_DEYU_DIRECTOR,
    ROLE_PARENT,
    ROLE_STUDENT,
    ROLE_SUBJECT_TEACHER,
    ROLE_TEACHER,
    ROLES, ROLE_DORM,
    User,
)

from app.schemas.admin import (
    AdminStats,
    MonthlySmsScheduleIn,
    FamilyAccessPage,
    ClassTeacherLinkCreate,
    ClassTeacherLinkAdjustment,
    ClassTeacherLinkAdjustmentOut,
    ClassTeacherLinkOut,
    GuardianLinkCreate,
    GuardianLinkOut,
    ConsultantLinkCreate,
    ConsultantLinkOut,
    InviteCodeCreate,
    InviteCodeOut,
)

router = APIRouter(prefix="/admin", tags=["admin"])

_admin_only = require_roles([ROLE_ADMIN])

_CODE_CHARS = string.ascii_uppercase + string.digits


def _schedule_month(month: str):
    try:
        value = date.fromisoformat(month + "-01")
        if not 2000 <= value.year <= 9998:
            raise ValueError
        return value
    except ValueError:
        raise HTTPException(400, "请选择有效的提醒月份")


@router.get("/monthly-sms/{month}")
def get_monthly_schedule(month: str, db: Session = Depends(get_db), user: User = Depends(_admin_only)):
    return schedule_info(db, _schedule_month(month))


@router.put("/monthly-sms/{month}")
def set_monthly_schedule(month: str, body: MonthlySmsScheduleIn, db: Session = Depends(get_db),
                         user: User = Depends(_admin_only)):
    key = _schedule_month(month)
    if body.start_date.replace(day=1) != key:
        raise HTTPException(400, "开始日期须在所选提醒月份内")
    lock_month(db, key)
    info = schedule_info(db, key)
    if info["locked"]:
        raise HTTPException(409, "该月已发送提醒或已过可设置时间")
    if body.start_date < info["earliest"]:
        raise HTTPException(400, "请选择北京时间上午 9 点尚未到达的日期")
    db.merge(MonthlySmsSchedule(month=key, start_date=body.start_date, updated_by=user.id))
    db.commit()
    return schedule_info(db, key)


@router.get("/family-access-logs", response_model=FamilyAccessPage)
def family_access_logs(
    keyword: str = Query(default="", max_length=64),
    event: Literal["login", "view"] | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
    admin: User = Depends(_admin_only),
):
    query = db.query(FamilyAccessLog)
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="开始日期不能晚于结束日期")
    beijing = ZoneInfo("Asia/Shanghai")
    if start_date:
        query = query.filter(FamilyAccessLog.created_at >= datetime.combine(start_date, time.min, beijing))
    if end_date:
        query = query.filter(FamilyAccessLog.created_at <= datetime.combine(end_date, time.max, beijing))
    if keyword.strip():
        name = keyword.strip()
        query = query.filter(or_(FamilyAccessLog.actor_name.contains(name, autoescape=True),
                                 FamilyAccessLog.student_name.contains(name, autoescape=True)))
    if event:
        query = query.filter_by(event=event)
    total = query.count()
    items = query.order_by(FamilyAccessLog.created_at.desc(), FamilyAccessLog.id.desc()).offset(offset).limit(limit).all()
    return {"total": total, "items": items}


def _generate_code(length: int = 8) -> str:
    """生成随机大写字母+数字邀请码。"""
    return "".join(secrets.choice(_CODE_CHARS) for _ in range(length))


@router.get("/stats", response_model=AdminStats)
def admin_stats(db: Session = Depends(get_db), admin: User = Depends(_admin_only)):
    """系统概览：各类账号与业务对象数量。"""
    counts = {}
    for role in ROLES:
        counts[role] = db.query(User).filter(User.role == role).count()
    from app.models.student_case import StudentCase

    return AdminStats(
        user_count=sum(counts.values()),
        admin_count=counts[ROLE_ADMIN],
        teacher_count=counts[ROLE_TEACHER],
        student_count=counts[ROLE_STUDENT],
        parent_count=counts[ROLE_PARENT],
        deyu_director_count=counts.get(ROLE_DEYU_DIRECTOR, 0),
        consultant_count=counts.get(ROLE_CONSULTANT, 0),
        subject_teacher_count=counts.get(ROLE_SUBJECT_TEACHER, 0),
        class_count=db.query(Class).count(),
        case_count=db.query(StudentCase).count(),
    )


@router.post("/invite-codes", response_model=InviteCodeOut)
def create_invite_code(
    body: InviteCodeCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(_admin_only),
):
    """创建邀请码：支持管理员、班主任、德育主任、咨询老师、任课老师、学生和家长。"""
    if body.role not in ROLES or body.role == ROLE_DORM:
        raise HTTPException(status_code=400, detail="邀请码角色必须是 admin、teacher、deyu_director、consultant、subject_teacher、student 或 parent")
    code = _generate_code()
    # 保证生成的邀请码在库中唯一
    while db.query(InviteCode).filter(InviteCode.code == code).first():
        code = _generate_code()
    invite = InviteCode(
        code=code,
        role=body.role,
        status=INVITE_STATUS_ACTIVE,
        created_by=admin.id,
        expires_at=body.expires_at,
        max_uses=body.max_uses,
        used_count=0,
    )
    db.add(invite)
    db.commit()
    db.refresh(invite)
    return invite


@router.get("/invite-codes", response_model=list[InviteCodeOut])
def list_invite_codes(
    role: str = "",
    limit: int = Query(default=200, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    admin: User = Depends(_admin_only),
):
    q = db.query(InviteCode)
    if role:
        q = q.filter(InviteCode.role == role)
    return q.order_by(InviteCode.id.desc()).offset(offset).limit(limit).all()


@router.post("/invite-codes/{invite_id}/disable")
def disable_invite_code(
    invite_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(_admin_only),
):
    """停用邀请码（仅 active 状态可停用）。"""
    invite = db.get(InviteCode, invite_id)
    if invite is None:
        raise HTTPException(status_code=404, detail="邀请码不存在")
    if invite.status == INVITE_STATUS_ACTIVE:
        invite.status = INVITE_STATUS_DISABLED
        db.commit()
    return {"ok": True}


@router.get("/guardian-links", response_model=list[GuardianLinkOut])
def list_guardian_links(
    limit: int = Query(default=200, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    admin: User = Depends(_admin_only),
):
    result = []
    for link in db.query(StudentGuardian).order_by(StudentGuardian.id.desc()).offset(offset).limit(limit).all():
        parent = db.get(User, link.parent_id)
        student = db.get(User, link.student_id)
        result.append({
            **GuardianLinkOut.model_validate(link).model_dump(),
            "parent_name": parent.name if parent else "",
            "student_name": student.name if student else "",
        })
    return result


@router.post("/guardian-links", response_model=GuardianLinkOut)
def create_guardian_link(
    body: GuardianLinkCreate,
    db: Session = Depends(get_db),
    admin: User = Depends(_admin_only),
):
    parent = db.get(User, body.parent_id)
    student = db.get(User, body.student_id)
    if parent is None or parent.role != ROLE_PARENT:
        raise HTTPException(status_code=400, detail="所选账号不是家长")
    if student is None or student.role != ROLE_STUDENT:
        raise HTTPException(status_code=400, detail="所选账号不是学生")
    existing = db.query(StudentGuardian).filter_by(
        parent_id=body.parent_id, student_id=body.student_id
    ).first()
    if existing:
        raise HTTPException(status_code=409, detail="该家长已关联此学生")
    link = StudentGuardian(**body.model_dump())
    db.add(link)
    db.commit()
    db.refresh(link)
    return {
        **GuardianLinkOut.model_validate(link).model_dump(),
        "parent_name": parent.name,
        "student_name": student.name,
    }


@router.delete("/guardian-links/{link_id}")
def delete_guardian_link(
    link_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(_admin_only),
):
    link = db.get(StudentGuardian, link_id)
    if link is None:
        raise HTTPException(status_code=404, detail="家长学生关系不存在")
    db.delete(link)
    db.commit()
    return {"ok": True}


def _consultant_out(db: Session, link: StudentConsultant) -> dict:
    consultant = db.get(User, link.consultant_id)
    student = db.get(User, link.student_id)
    return {
        **ConsultantLinkOut.model_validate(link).model_dump(),
        "consultant_name": consultant.name if consultant else "",
        "consultant_username": consultant.username if consultant else "",
        "student_name": student.name if student else "",
        "student_username": student.username if student else "",
        "student_channel": getattr(student, "channel", "") or "" if student else "",
    }


@router.get("/consultant-links", response_model=list[ConsultantLinkOut])
def list_consultant_links(db: Session = Depends(get_db), admin: User = Depends(_admin_only)):
    return [_consultant_out(db, link) for link in db.query(StudentConsultant).order_by(StudentConsultant.id.desc()).all()]


@router.post("/consultant-links", response_model=ConsultantLinkOut)
def create_consultant_link(body: ConsultantLinkCreate, db: Session = Depends(get_db), admin: User = Depends(_admin_only)):
    consultant = db.get(User, body.consultant_id)
    student = db.get(User, body.student_id)
    if consultant is None or consultant.role not in (ROLE_TEACHER, ROLE_CONSULTANT):
        raise HTTPException(status_code=400, detail="所选账号不是教师或咨询老师")
    if student is None or student.role != ROLE_STUDENT:
        raise HTTPException(status_code=400, detail="所选账号不是学生")
    if db.query(StudentConsultant).filter_by(consultant_id=body.consultant_id, student_id=body.student_id).first():
        raise HTTPException(status_code=409, detail="该咨询老师已关联此学生")
    link = StudentConsultant(**body.model_dump())
    db.add(link)
    db.commit()
    db.refresh(link)
    return _consultant_out(db, link)


@router.delete("/consultant-links/{link_id}")
def delete_consultant_link(link_id: int, db: Session = Depends(get_db), admin: User = Depends(_admin_only)):
    link = db.get(StudentConsultant, link_id)
    if link is None:
        raise HTTPException(status_code=404, detail="咨询老师与学生关系不存在")
    db.delete(link)
    db.commit()
    return {"ok": True}


def _class_teacher_out(db: Session, link: ClassTeacher) -> dict:
    teacher = db.get(User, link.teacher_id)
    cls = db.get(Class, link.class_id)
    return {
        **ClassTeacherLinkOut.model_validate(link).model_dump(),
        "teacher_name": teacher.name if teacher else "",
        "teacher_username": teacher.username if teacher else "",
        "class_name": cls.name if cls else "",
    }


@router.get("/class-teacher-links", response_model=list[ClassTeacherLinkOut])
def list_class_teacher_links(db: Session = Depends(get_db), admin: User = Depends(_admin_only)):
    """任课关系列表：班级—任课老师—学科，用于划定任课老师可见范围。"""
    return [_class_teacher_out(db, link) for link in db.query(ClassTeacher).order_by(ClassTeacher.id.desc()).all()]


@router.post("/class-teacher-links", response_model=ClassTeacherLinkOut)
def create_class_teacher_link(body: ClassTeacherLinkCreate, db: Session = Depends(get_db), admin: User = Depends(_admin_only)):
    """为班级分配任课老师与所带学科；同一班级+老师+学科不可重复分配。"""
    teacher = db.get(User, body.teacher_id)
    cls = db.get(Class, body.class_id)
    if teacher is None or teacher.role != ROLE_SUBJECT_TEACHER:
        raise HTTPException(status_code=400, detail="所选账号不是任课老师")
    if cls is None:
        raise HTTPException(status_code=404, detail="班级不存在")
    subject = body.subject.strip()
    if not subject:
        raise HTTPException(status_code=400, detail="请填写所带学科")
    if db.query(ClassTeacher).filter_by(class_id=body.class_id, teacher_id=body.teacher_id, subject=subject).first():
        raise HTTPException(status_code=409, detail="该任课老师已分配此班级此学科")
    link = ClassTeacher(class_id=body.class_id, teacher_id=body.teacher_id, role="subject_teacher", subject=subject)
    db.add(link)
    db.commit()
    db.refresh(link)
    return _class_teacher_out(db, link)


@router.put("/class-teacher-links/{link_id}", response_model=ClassTeacherLinkAdjustmentOut)
def adjust_class_teacher_link(
    link_id: int, body: ClassTeacherLinkAdjustment,
    db: Session = Depends(get_db), admin: User = Depends(_admin_only),
):
    from app.services.teacher_adjustment_service import adjust_class_teacher

    link, updated_plans = adjust_class_teacher(db, link_id, body, admin)
    return {**_class_teacher_out(db, link), "updated_plans": updated_plans}


@router.delete("/class-teacher-links/{link_id}")
def delete_class_teacher_link(link_id: int, db: Session = Depends(get_db), admin: User = Depends(_admin_only)):
    link = db.get(ClassTeacher, link_id)
    if link is None:
        raise HTTPException(status_code=404, detail="任课关系不存在")
    db.delete(link)
    db.commit()
    return {"ok": True}


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(_admin_only),
):
    """删除用户。管理员不能删除自己；存在关联数据时返回 409 提示改用禁用。"""
    target = db.get(User, user_id)
    if target is None:
        raise HTTPException(status_code=404, detail="用户不存在")
    if target.id == admin.id:
        raise HTTPException(status_code=400, detail="不能删除当前登录账号")

    has_classes = (
        db.query(Class).filter(Class.teacher_id == user_id).first()
        if target.role == ROLE_TEACHER
        else None
    )
    has_invites = (
        db.query(InviteCode)
        .filter(
            (InviteCode.created_by == user_id) | (InviteCode.used_by == user_id)
        )
        .first()
    )
    if has_classes is not None:
        raise HTTPException(status_code=409, detail="该教师名下存在班级，请改用禁用")
    if has_invites is not None:
        raise HTTPException(status_code=409, detail="存在关联的邀请码记录，请改用禁用")

    # users.id 被总案、周测、月评、打卡等十余张业务表引用且多为 RESTRICT 外键，
    # 无法在删除前逐表穷举；统一捕获外键冲突转为 409，避免直接抛 500。
    try:
        db.delete(target)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="该用户存在关联业务数据，请改用禁用")
    return {"ok": True}
