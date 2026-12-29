"""高三一生一案 API：总案、学科方案、目标任务、打卡、督查与版本。"""

from copy import deepcopy
from datetime import date, datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile, File
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import String, cast, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user, require_roles
from app.core.config import settings
from app.core.database import get_db
from app.core.pagination import MAX_LIMIT
from app.models.class_ import Class, ClassStudent, ClassTeacher, StudentGuardian
from app.models.dormitory import DormStay
from app.models.student_case import (
    CASE_STATUSES,
    CASE_STATUS_ADJUSTED,
    CASE_STATUS_DRAFT,
    CASE_STATUS_PENDING_CONFIRMATION,
    CASE_STATUS_REVISION_REQUIRED,
    CaseCycle,
    CaseAuditLog,
    CaseGoal,
    CaseImportBatch,
    CaseImportDocument,
    CaseReview,
    CaseStudentProfile,
    CaseTask,
    CaseVersion,
    StudentCase,
    SubjectPlan,
    SubjectSuggestion,
    TaskCheckin,
)
from app.models.user import ROLE_ADMIN, ROLE_CONSULTANT, ROLE_DEYU_DIRECTOR, ROLE_PARENT, ROLE_STUDENT, ROLE_SUBJECT_TEACHER, ROLE_TEACHER, User
from app.schemas.student_case import (
    AdminCaseStatusChange,
    CaseCycleCreate,
    CaseCycleOut,
    CaseGoalCreate,
    CaseGoalOut,
    CaseImportBatchOut,
    CaseImportDocumentOut,
    CaseProgressOut,
    CaseReviewCreate,
    CaseReviewOut,
    DeyuReviewDecision,
    TaskChangeDecide,
    TaskChangeRequestCreate,
    TaskChangeRequestOut,
    CaseStudentProfileOut,
    CaseStudentProfileUpsert,
    CaseTaskCreate,
    CaseTaskOut,
    CaseVersionOut,
    StudentCaseCreate,
    StudentCaseDetail,
    StudentCaseOut,
    StudentCaseTransition,
    StudentCaseUpdate,
    SubjectPlanOut,
    SubjectPlanAssignment,
    SubjectPlanUpsert,
    SubjectSuggestionCreate,
    SubjectSuggestionOut,
    TaskCheckinCreate,
    TaskCheckinOut,
)
from app.services.family_access import record_family_access
from app.services.student_case_service import (
    PARENT_VISIBLE_STATUSES,
    family_student_ids,
    STUDENT_VISIBLE_STATUSES,
    audit,
    can_consultant_manage,
    can_fill_subject_plan,
    SUBJECT_PLAN_EDIT_STATUSES,
    is_head_teacher,
    require_case_access,
    require_case_manager,
    teacher_subjects,
    transition_case,
    verify_case_membership,
)
from app.services.case_export import build_case_export_bytes
from app.services.case_monthly_export import case_monthly_comments
from app.services.subject_plan_display import serialize_subject_plans

router = APIRouter(prefix="/student-cases", tags=["student-cases"])
# 校长 + 德育主任 + 班主任 + 咨询老师 + 任课老师均可查看督查进度；仅班主任可写
_staff = require_roles([ROLE_ADMIN, ROLE_DEYU_DIRECTOR, ROLE_TEACHER, ROLE_CONSULTANT, ROLE_SUBJECT_TEACHER])
# 学科建议提出人：非班主任的教师（含任课老师）；班主任请直接维护学科方案
_suggestion_author = require_roles([ROLE_TEACHER, ROLE_SUBJECT_TEACHER])
# 新建学生总案：班主任（须为该班班主任）+ 咨询老师（须关联该学生，见函数内校验）
_case_creator = require_roles([ROLE_TEACHER, ROLE_CONSULTANT])
# 总案内容维护：班主任（须为该班班主任）+ 咨询老师（自己关联学生的档案）
_case_maintainer = require_roles([ROLE_TEACHER, ROLE_CONSULTANT])
_deyu_director = require_roles([ROLE_DEYU_DIRECTOR])


def _mask_health_for_viewer(profile_data: dict, viewer_role: str) -> dict:
    """按健康单项脱敏；旧 health_visible=False 时继续整体隐藏，兼容历史档案。"""
    if viewer_role == ROLE_ADMIN:
        return profile_data
    masked = dict(profile_data)
    legacy_hidden = profile_data.get("health_visible") is False
    fields = {
        "allergy_history": "allergy_visible",
        "underlying_conditions": "underlying_conditions_visible",
        "other_health_notes": "other_health_notes_visible",
    }
    for value_field, visible_field in fields.items():
        if legacy_hidden or profile_data.get(visible_field) is False:
            masked[value_field] = ""
    return masked


def _enrich_checkin_attachments(checkins: list[TaskCheckin]) -> list[TaskCheckin]:
    """为打卡记录的附件补充预签名 URL，返回原始对象（属性已就地修改）。"""
    from app.storage import presigned_url

    for c in checkins:
        if c.attachments:
            for att in c.attachments:
                if "url" not in att:
                    att["url"] = presigned_url(att.get("object_name", ""))
    return checkins


def _detail(db: Session, case: StudentCase, user: User, *, include_history: bool = True) -> dict:
    tasks = db.query(CaseTask).filter_by(student_case_id=case.id).order_by(CaseTask.due_on).all()
    task_ids = [task.id for task in tasks]
    profile = db.query(CaseStudentProfile).filter_by(student_case_id=case.id).first()
    student = db.get(User, case.student_id)
    cls = db.get(Class, case.class_id) if case.class_id is not None else None
    guardians = db.query(StudentGuardian).filter_by(student_id=case.student_id).all()
    guardian_accounts = []
    for link in guardians:
        parent = db.get(User, link.parent_id)
        if parent:
            guardian_accounts.append(
                {"id": link.id, "parent_id": parent.id, "username": parent.username, "name": parent.name, "relationship": link.relationship}
            )
    default_profile = {
        "id": None,
        "student_case_id": case.id,
        "student_name": student.name if student else "",
        "gender": "",
        "ethnicity": "",
        "source_school": "",
        "dorm_number": "",
        "grade": cls.grade if cls else "",
        "parent_evaluation": "",
        "primary_needs": "",
        "allergy_history": "",
        "underlying_conditions": "",
        "other_health_notes": "",
        "health_visible": True,
        "allergy_visible": True,
        "underlying_conditions_visible": True,
        "other_health_notes_visible": True,
        "parent_name": "",
        "parent_phone": "",
        "parent_relationship": "",
        "entrance_scores": "",
        "entrance_total_score": None,
        "entrance_chinese": None,
        "entrance_math": None,
        "entrance_english": None,
        "entrance_physics": None,
        "entrance_chemistry": None,
        "entrance_biology": None,
        "entrance_politics": None,
        "entrance_history": None,
        "entrance_geography": None,
    }
    if profile is not None:
        # SQLAlchemy 对象转 dict 以便做权限过滤，避免直接修改 ORM 导致意外提交
        profile_dict = {c.name: getattr(profile, c.name) for c in CaseStudentProfile.__table__.columns}
        # 学生基本资料可从学籍补齐；读取时不推断或补写家长联系方式。
        student_backfill_fields: list[str] = []
        if student is not None:
            for fld in ("gender", "ethnicity", "source_school", "dorm_number", "grade"):
                if not (profile_dict.get(fld) or "").strip():
                    val = getattr(student, fld, "") or ""
                    if val:
                        profile_dict[fld] = val
                        if fld != "grade":  # grade 仅展示兜底，避免覆盖档案年级
                            student_backfill_fields.append(fld)
            if not (profile_dict.get("student_name") or "").strip() and student.name:
                profile_dict["student_name"] = student.name
                student_backfill_fields.append("student_name")
        if student_backfill_fields:
            try:
                for fld in student_backfill_fields:
                    if profile_dict.get(fld) and not (getattr(profile, fld, "") or "").strip():
                        setattr(profile, fld, profile_dict[fld])
                db.flush()
                db.commit()
            except Exception:
                db.rollback()
        profile_out = _mask_health_for_viewer(profile_dict, user.role)
    else:
        # 尚未建档案明细时也用监护人/学生表兜底，避免新建学生后档案页直接显示空白
        if student is not None:
            for fld in ("gender", "ethnicity", "source_school", "dorm_number"):
                if getattr(student, fld, ""):
                    default_profile[fld] = getattr(student, fld)
            if student.name:
                default_profile["student_name"] = student.name
        profile_out = default_profile
    profile_out["dorm_managed"] = db.query(DormStay.id).filter_by(student_id=case.student_id).first() is not None
    if student and user.role in (ROLE_TEACHER, ROLE_ADMIN, ROLE_DEYU_DIRECTOR):
        profile_out["residence_type"] = student.residence_type
    if student and student.residence_type == "day":
        profile_out["dorm_number"] = ""
    if profile_out["dorm_managed"] and student is not None:
        profile_out["dorm_number"] = student.dorm_number
        if user.role in (ROLE_SUBJECT_TEACHER, ROLE_CONSULTANT):
            profile_out["dorm_number"] = ""
    review_query = db.query(CaseReview).filter_by(student_case_id=case.id)
    if user.role in (ROLE_PARENT, ROLE_STUDENT):
        # 学号和旧家长账号使用相同的只读、脱敏规则
        review_query = None
        # 家长响应不得包含其他监护人账号/手机号，按矩阵脱敏
        guardian_accounts = []
        # 家长侧不暴露 parent_phone、健康明细等敏感信息
        if isinstance(profile_out, dict):
            profile_out = {
                **profile_out,
                "parent_phone": "",
                "allergy_history": "",
                "underlying_conditions": "",
                "other_health_notes": "",
            }
    if user.role == ROLE_CONSULTANT:
        # 咨询老师：不暴露督查复盘，不暴露健康明细
        review_query = review_query.filter(False)
        guardian_accounts = []
        if isinstance(profile_out, dict):
            profile_out = {
                **profile_out,
                "parent_phone": "",
                "allergy_history": "",
                "underlying_conditions": "",
                "other_health_notes": "",
            }
    # 任课老师：与班主任同等的档案可见性（健康按档案可见性开关脱敏），
    # 学科方案按所带学科过滤；只有明确分配给本人的科目可以直接填写。
    result = {
        **_case_out(db, case),
        "education_stage": cls.education_stage if cls else None,
        "viewer_role": user.role,
        "can_manage": (user.role == ROLE_TEACHER and is_head_teacher(db, case.class_id, user.id))
        or can_consultant_manage(db, case, user),
        "student_profile": profile_out,
        "guardian_accounts": guardian_accounts,
        "subject_plans": (
            db.query(SubjectPlan).filter_by(student_case_id=case.id).filter(
                or_(SubjectPlan.teacher_id == user.id, SubjectPlan.subject.in_(teacher_subjects(db, case.class_id, user.id)))
            ).order_by(SubjectPlan.id).all()
            if (user.role == ROLE_TEACHER and not is_head_teacher(db, case.class_id, user.id))
            or user.role == ROLE_SUBJECT_TEACHER
            else db.query(SubjectPlan).filter_by(student_case_id=case.id).order_by(SubjectPlan.id).all()
        ),
        "goals": db.query(CaseGoal).filter_by(student_case_id=case.id).order_by(CaseGoal.id).all(),
        "tasks": tasks,
        "task_checkins": (
            _enrich_checkin_attachments(
                db.query(TaskCheckin)
                .filter(TaskCheckin.task_id.in_(task_ids))
                .order_by(TaskCheckin.checked_in_at.desc())
                .all()
            )
            if include_history and task_ids
            else []
        ),
    }
    plans = db.query(SubjectPlan).filter_by(student_case_id=case.id).all()
    result["editable_subjects"] = [p.subject for p in plans if can_fill_subject_plan(db, case, user, p)]
    result["can_assign_subjects"] = result["can_manage"] and case.status in SUBJECT_PLAN_EDIT_STATUSES and case.class_id is not None
    result["subject_teacher_options"] = [
        {"teacher_id": teacher.id, "teacher_name": teacher.name, "subject": link.subject}
        for link, teacher in db.query(ClassTeacher, User).join(User, User.id == ClassTeacher.teacher_id).filter(
            ClassTeacher.class_id == case.class_id,
            ClassTeacher.role == "subject_teacher",
            ClassTeacher.subject != "德育",
            ClassTeacher.subject != "",
            User.role.in_([ROLE_TEACHER, ROLE_SUBJECT_TEACHER]),
            User.status == "active",
        ).order_by(ClassTeacher.subject, User.id).all()
    ] if result["can_manage"] and case.class_id is not None else []
    if include_history and review_query is not None:
        result["reviews"] = review_query.order_by(CaseReview.reviewed_at.desc()).all()
    return result


def _case_out(db: Session, case: StudentCase) -> dict:
    data = StudentCaseOut.model_validate(case).model_dump()
    student = db.get(User, case.student_id)
    profile = db.query(CaseStudentProfile).filter_by(student_case_id=case.id).first()
    cls = db.get(Class, case.class_id) if case.class_id is not None else None
    data["student_name"] = profile.student_name if profile and profile.student_name else (student.name if student else None)
    data["class_name"] = cls.name if cls else None
    data["class_starts_on"] = cls.school_year_starts_on if cls else None
    return data


@router.post("/cycles", response_model=CaseCycleOut)
def create_cycle(
    body: CaseCycleCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_ADMIN, ROLE_CONSULTANT])),
):
    cycle = CaseCycle(**body.model_dump(), grade="高三")
    db.add(cycle)
    db.flush()
    audit(db, user.id, "cycle.create", "case_cycle", cycle.id)
    db.commit()
    db.refresh(cycle)
    return cycle


@router.get("/cycles", response_model=list[CaseCycleOut])
def list_cycles(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return db.query(CaseCycle).order_by(CaseCycle.starts_on.desc()).all()


@router.get("/my-case", response_model=StudentCaseDetail)
def my_case(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_STUDENT])),
):
    """学生自查：返回本人最新一条可见状态的总案详情。"""
    case = (
        db.query(StudentCase)
        .filter(
            StudentCase.student_id == user.id,
            StudentCase.status.in_(STUDENT_VISIBLE_STATUSES),
        )
        .order_by(StudentCase.updated_at.desc())
        .first()
    )
    if case is None:
        raise HTTPException(status_code=404, detail="暂无可查看档案")
    result = StudentCaseDetail.model_validate(_detail(db, case, user))
    record_family_access(db, user, "view", f"学生档案 #{case.id} · 第{case.version}版")
    return result


@router.get("/children", response_model=list[StudentCaseOut])
def family_cases(
    cycle_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_PARENT, ROLE_STUDENT])),
):
    student_ids = family_student_ids(db, user)
    query = db.query(StudentCase).filter(
        StudentCase.student_id.in_(student_ids),
        StudentCase.status.in_(PARENT_VISIBLE_STATUSES),
    )
    if cycle_id is not None:
        query = query.filter(StudentCase.cycle_id == cycle_id)
    result = [_case_out(db, case) for case in query.order_by(StudentCase.updated_at.desc()).all()]
    record_family_access(db, user, "view", "学生档案目录")
    return result


@router.get("/progress", response_model=CaseProgressOut)
def supervision_progress(
    class_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(_staff),
):
    query = db.query(StudentCase)
    if class_id is not None:
        if user.role == ROLE_TEACHER and not (
            is_head_teacher(db, class_id, user.id) or teacher_subjects(db, class_id, user.id)
        ):
            raise HTTPException(status_code=403, detail="无权查看该班级进展")
        if user.role == ROLE_SUBJECT_TEACHER and not teacher_subjects(db, class_id, user.id):
            raise HTTPException(status_code=403, detail="无权查看该班级进展")
        query = query.filter(StudentCase.class_id == class_id)
    elif user.role == ROLE_CONSULTANT:
        # 咨询老师只能查看关联学生的档案
        from app.models.class_ import StudentConsultant
        student_ids = [
            row.student_id
            for row in db.query(StudentConsultant).filter_by(consultant_id=user.id).all()
        ]
        query = query.filter(StudentCase.student_id.in_(student_ids))
    elif user.role == ROLE_SUBJECT_TEACHER:
        # 任课老师只能查看所带学科班级的档案
        class_ids = [
            row.class_id
            for row in db.query(ClassTeacher).filter(ClassTeacher.teacher_id == user.id).all()
        ]
        query = query.filter(StudentCase.class_id.in_(class_ids or [-1]))
    elif user.role == ROLE_TEACHER:
        legacy_ids = [row.id for row in db.query(Class).filter(Class.teacher_id == user.id)]
        relation_ids = [row.class_id for row in db.query(ClassTeacher).filter(ClassTeacher.teacher_id == user.id)]
        plan_case_ids = [row.student_case_id for row in db.query(SubjectPlan).filter(SubjectPlan.teacher_id == user.id)]
        from app.models.class_transfer import ClassTransferItem
        from app.services.class_transfer_service import current_head_student_ids
        history_scope = StudentCase.student_id.in_(current_head_student_ids(db, user)) & db.query(ClassTransferItem.id).filter(
            ClassTransferItem.student_id == StudentCase.student_id, ClassTransferItem.source_class_id == StudentCase.class_id).exists()
        query = query.filter(or_(StudentCase.class_id.in_(set(legacy_ids + relation_ids)), StudentCase.id.in_(plan_case_ids or [-1]), history_scope))
    elif user.role not in (ROLE_ADMIN, ROLE_DEYU_DIRECTOR):
        # 学生不属于一生一案的内容管理或发布对象，保留其原作业系统权限即可。
        query = query.filter(StudentCase.id == -1)
    cases = query.all()
    ids = [row.id for row in cases]
    overdue = 0
    long_unreviewed = 0
    if ids:
        overdue = db.query(func.count(CaseTask.id)).filter(
            CaseTask.student_case_id.in_(ids),
            CaseTask.due_on < date.today(),
            CaseTask.status.notin_(["completed", "cancelled"]),
        ).scalar() or 0
        reviewed_case_ids = {
            row[0] for row in db.query(CaseReview.student_case_id).filter(
                CaseReview.student_case_id.in_(ids)
            ).distinct()
        }
        long_unreviewed = len(set(ids) - reviewed_case_ids)
    counts = {status: 0 for status in CASE_STATUSES}
    for row in cases:
        counts[row.status] += 1
    return {"total": len(cases), **counts, "overdue_tasks": overdue, "long_unreviewed": long_unreviewed}


@router.get("/import-batches", response_model=list[CaseImportBatchOut])
def list_import_batches(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_ADMIN])),
):
    return db.query(CaseImportBatch).order_by(CaseImportBatch.created_at.desc()).all()


@router.get(
    "/import-batches/{batch_id}/documents",
    response_model=list[CaseImportDocumentOut],
)
def list_import_documents(
    batch_id: int,
    document_status: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_ADMIN])),
):
    if db.get(CaseImportBatch, batch_id) is None:
        raise HTTPException(status_code=404, detail="导入批次不存在")
    query = db.query(CaseImportDocument).filter_by(batch_id=batch_id)
    if document_status:
        query = query.filter(CaseImportDocument.status == document_status)
    return query.order_by(
        CaseImportDocument.detected_student_name,
        CaseImportDocument.source_version,
    ).all()


def _resolve_student_class(db: Session, student_id: int) -> int | None:
    """按学生所在班级自动归属：仅一个班级直接用，多个取最近加入，无班级返回 None。"""
    from app.models.class_ import ClassStudent

    memberships = (
        db.query(ClassStudent)
        .filter_by(student_id=student_id)
        .order_by(ClassStudent.joined_at.desc())
        .all()
    )
    if not memberships:
        return None
    return memberships[0].class_id


@router.post("", response_model=StudentCaseOut)
def create_student_case(
    body: StudentCaseCreate,
    db: Session = Depends(get_db),
    user: User = Depends(_case_creator),
):
    cycle = db.get(CaseCycle, body.cycle_id)
    if cycle is None:
        raise HTTPException(status_code=404, detail="学年周期不存在")
    # 班级可选：不传时按学生所在班级自动归属；无班级则建无班级档案，入班时自动挂靠
    class_id = body.class_id
    if class_id is None and user.role == ROLE_CONSULTANT:
        class_id = _resolve_student_class(db, body.student_id)
    cls = db.get(Class, class_id) if class_id is not None else None
    if class_id is not None and cls is None:
        raise HTTPException(status_code=404, detail="班级不存在")
    if user.role == ROLE_TEACHER:
        if class_id is None:
            raise HTTPException(status_code=422, detail="请选择班级")
        if not is_head_teacher(db, class_id, user.id):
            raise HTTPException(status_code=403, detail="仅班主任可建立学生总案")
    elif user.role == ROLE_CONSULTANT:
        # 咨询老师仅为已关联学生建档，班级可后补；
        # 有班级时归属班主任默认取班级班主任，无班级时暂归自己、入班后转交班主任。
        from app.models.class_ import StudentConsultant

        student = db.get(User, body.student_id)
        if student is None or student.role != ROLE_STUDENT:
            raise HTTPException(status_code=404, detail="学生不存在")
        if class_id is not None:
            verify_case_membership(db, body.student_id, class_id)
        link = db.query(StudentConsultant).filter_by(
            consultant_id=user.id, student_id=body.student_id
        ).first()
        if link is None:
            raise HTTPException(status_code=403, detail="请先关联该学生再建立一生一案")
        body.owner_teacher_id = cls.teacher_id if cls else user.id
    else:
        raise HTTPException(status_code=403, detail="仅班主任可建立学生总案")
    body.class_id = class_id
    if class_id is not None:
        verify_case_membership(db, body.student_id, class_id)
    # 家长反馈属于学生基本资料，不得混入总体问题和升学目标等总案诊断字段。
    case_data = body.model_dump(exclude={"parent_evaluation", "primary_needs"})
    case = StudentCase(**case_data)
    db.add(case)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="该学生在此周期已有总案") from exc
    student = db.get(User, body.student_id)
    profile = CaseStudentProfile(
        student_case_id=case.id,
        student_name=student.name if student else "",
        gender=getattr(student, "gender", "") or "",
        ethnicity=getattr(student, "ethnicity", "") or "",
        source_school=getattr(student, "source_school", "") or "",
        dorm_number=getattr(student, "dorm_number", "") or "",
        grade=getattr(student, "grade", "") or (cls.grade if cls else "") or "",
        parent_evaluation=body.parent_evaluation.strip(),
        primary_needs=body.primary_needs.strip(),
    )
    db.add(profile)
    db.flush()
    audit(db, user.id, "case.create", "student_case", case.id, case.id)
    audit(
        db,
        user.id,
        "student_profile.create",
        "case_student_profile",
        profile.id,
        case.id,
        {"fields": ["student_name", "grade", "parent_evaluation", "primary_needs"]},
    )
    db.commit()
    db.refresh(case)
    return _case_out(db, case)


@router.get("/subject-plan-reminders")
def subject_plan_reminders(
    offset: int = Query(0, ge=0),
    limit: int = Query(10, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_TEACHER, ROLE_SUBJECT_TEACHER])),
):
    # 以最近一次明确分配和本人保存的审计序号判断待办；改派保留旧内容仍需新老师处理。
    assigned = db.query(
        CaseAuditLog.entity_id.label("plan_id"),
        func.max(CaseAuditLog.id).label("log_id"),
    ).filter_by(action="subject_plan.assigned", entity_type="subject_plan").group_by(CaseAuditLog.entity_id).subquery()
    saved = db.query(
        CaseAuditLog.entity_id.label("plan_id"),
        func.max(CaseAuditLog.id).label("log_id"),
    ).filter_by(action="subject_plan.upsert", entity_type="subject_plan", actor_id=user.id).filter(
        # 旧日志没有内容标记，沿用历史保存记录；新日志明确排除空白保存。
        func.coalesce(CaseAuditLog.detail["has_content"].as_boolean(), True).is_(True),
    ).group_by(CaseAuditLog.entity_id).subquery()
    empty_content = func.length(func.trim(func.concat(
        SubjectPlan.problem_location, SubjectPlan.cause_analysis, SubjectPlan.struggle_goal,
        SubjectPlan.gaokao_requirement, SubjectPlan.reinforcement,
    ))) == 0
    query = db.query(SubjectPlan, StudentCase, User.name, Class.name).join(
        StudentCase, StudentCase.id == SubjectPlan.student_case_id,
    ).join(User, User.id == StudentCase.student_id).outerjoin(
        Class, Class.id == StudentCase.class_id,
    ).join(assigned, assigned.c.plan_id == cast(SubjectPlan.id, String)).outerjoin(
        saved, saved.c.plan_id == assigned.c.plan_id,
    ).filter(
        SubjectPlan.teacher_id == user.id,
        SubjectPlan.subject != "德育",
        StudentCase.status.in_(SUBJECT_PLAN_EDIT_STATUSES),
        or_(saved.c.log_id.is_(None), saved.c.log_id < assigned.c.log_id, empty_content),
    )
    total = query.count()
    rows = query.order_by(assigned.c.log_id.desc(), SubjectPlan.id).offset(offset).limit(limit).all()
    return {"total": total, "items": [
        {"plan_id": plan.id, "case_id": case.id, "student_name": student_name,
         "class_name": class_name or "未分班", "subject": plan.subject}
        for plan, case, student_name, class_name in rows
    ]}


@router.get("", response_model=list[StudentCaseOut])
def list_student_cases(
    class_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    query = db.query(StudentCase)
    if user.role in (ROLE_PARENT, ROLE_STUDENT):
        query = query.filter(
            StudentCase.student_id.in_(family_student_ids(db, user)),
            StudentCase.status.in_(PARENT_VISIBLE_STATUSES),
        )
    elif user.role == ROLE_CONSULTANT:
        # 咨询老师只能查看关联学生的档案
        from app.models.class_ import StudentConsultant
        student_ids = [
            row.student_id
            for row in db.query(StudentConsultant).filter_by(consultant_id=user.id).all()
        ]
        query = query.filter(StudentCase.student_id.in_(student_ids))
    elif user.role == ROLE_SUBJECT_TEACHER:
        # 任课老师只能查看所带学科班级的档案
        class_ids = [
            row.class_id
            for row in db.query(ClassTeacher).filter(ClassTeacher.teacher_id == user.id).all()
        ]
        query = query.filter(StudentCase.class_id.in_(class_ids or [-1]))
    elif user.role == ROLE_TEACHER:
        legacy_ids = [row.id for row in db.query(Class).filter(Class.teacher_id == user.id)]
        relation_ids = [row.class_id for row in db.query(ClassTeacher).filter(ClassTeacher.teacher_id == user.id)]
        from app.models.class_transfer import ClassTransferItem
        from app.services.class_transfer_service import current_head_student_ids
        history_scope = StudentCase.student_id.in_(current_head_student_ids(db, user)) & db.query(ClassTransferItem.id).filter(
            ClassTransferItem.student_id == StudentCase.student_id, ClassTransferItem.source_class_id == StudentCase.class_id).exists()
        query = query.filter(or_(StudentCase.class_id.in_(set(legacy_ids + relation_ids)), history_scope))
    elif user.role not in (ROLE_ADMIN, ROLE_DEYU_DIRECTOR):
        query = query.filter(StudentCase.id == -1)
    if class_id is not None:
        query = query.filter(StudentCase.class_id == class_id)
    if status is not None:
        if status not in CASE_STATUSES:
            raise HTTPException(status_code=400, detail="未知总案状态")
        query = query.filter(StudentCase.status == status)
    return [_case_out(db, row) for row in query.order_by(StudentCase.updated_at.desc()).offset(offset).limit(limit).all()]


@router.get("/{case_id}", response_model=StudentCaseDetail)
def get_student_case(
    case_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    case = require_case_access(db, case_id, user)
    detail = _detail(db, case, user)
    detail["subject_plans"] = serialize_subject_plans(db, case, detail["subject_plans"])
    if user.role in (ROLE_PARENT, ROLE_STUDENT):
        # 提交访问流水会过期 ORM 实例；先保留已脱敏、已补齐附件链接的响应。
        result = StudentCaseDetail.model_validate(detail)
        record_family_access(db, user, "view", f"学生档案 #{case.id} · 第{case.version}版",
                             student_id=case.student_id, student_name=result.student_name)
        return result
    return detail


@router.get("/{case_id}/export")
def export_student_case(
    case_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    # 导出权限与查看一致：家长仅可见已确认版本，班主任/管理员可见全部
    case = require_case_access(db, case_id, user)
    detail = _detail(db, case, user, include_history=False)
    cycle = db.get(CaseCycle, case.cycle_id)
    # 复用详情页的脱敏档案、班级及逐科任课姓名，历史班主任占位账号不能作为授课人。
    student_name = (detail["student_name"] or "").strip() or "学生"
    plans = serialize_subject_plans(db, case, detail["subject_plans"])
    data = build_case_export_bytes(
        case=case,
        student_name=student_name,
        class_name=detail["class_name"] or "未分班",
        cycle_name=cycle.name if cycle else "",
        education_stage=detail["education_stage"],
        subject_plans=[SubjectPlanOut.model_validate(plan) for plan in plans],
        tasks=detail["tasks"],
        monthly_comments=case_monthly_comments(db, case, cycle, user),
        cycle=cycle,
        profile=detail.get("student_profile"),
        goals=detail["goals"],
        guardians=detail["guardian_accounts"],
    )
    audit(db, user.id, "case.export", "student_case", case.id, case.id, {"version": case.version, "status": case.status})
    record_family_access(db, user, "view", f"导出学生档案 #{case.id} · 第{case.version}版",
                         student_id=case.student_id, student_name=detail["student_name"], commit=False)
    db.commit()
    filename = f"{student_name}_一生一案_V{case.version}.docx"
    return StreamingResponse(
        iter([data]),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}; filename=\"export.docx\"",
            "X-Case-Version": str(case.version),
            "X-Case-Status": case.status,
            "X-Case-Export-Implementation": "docx-case-v3",
        },
    )


@router.patch("/{case_id}", response_model=StudentCaseOut)
def update_student_case(
    case_id: int,
    body: StudentCaseUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(_case_maintainer),
):
    case = require_case_access(db, case_id, user, write=True)
    require_case_manager(db, case, user)
    changes = body.model_dump(exclude_none=True, exclude={"change_reason"})
    if case.status not in {"draft", "revision_required", "pending_review"} and changes:
        # 执行中的正式内容不得无痕覆盖；阶段复盘态允许编辑下一阶段内容，
        # 已调整待送审(adjusted)与送审中锁定，调整前先走复盘状态机。
        raise HTTPException(status_code=409, detail="执行中的总案须先进入阶段复盘并生成新版本")
    for field, value in changes.items():
        setattr(case, field, value)
    audit(db, user.id, "case.update", "student_case", case.id, case.id, {"fields": list(changes)})
    db.commit()
    db.refresh(case)
    return _case_out(db, case)


@router.put("/{case_id}/student-profile", response_model=CaseStudentProfileOut)
def upsert_student_profile(
    case_id: int,
    body: CaseStudentProfileUpsert,
    db: Session = Depends(get_db),
    user: User = Depends(_case_maintainer),
):
    case = require_case_access(db, case_id, user, write=True)
    require_case_manager(db, case, user)
    profile = db.query(CaseStudentProfile).filter_by(student_case_id=case.id).first()
    if profile is None:
        profile = CaseStudentProfile(student_case_id=case.id)
        db.add(profile)
    # 基本资料允许在执行期补录，但每次变更都进入总案审计日志。
    changes = body.model_dump()
    # 和调寝按相同顺序锁定学籍。旧客户端保存其他资料时不可覆盖正式分床信息。
    student = db.query(User).filter_by(id=case.student_id).with_for_update().one()
    managed = db.query(DormStay.id).filter_by(student_id=case.student_id).first() is not None
    if managed or student.residence_type == "day":
        changes["dorm_number"] = student.dorm_number
    elif student.residence_type == "boarding" and not changes["dorm_number"].strip():
        changes["dorm_number"] = student.dorm_number
    # 家长使用孩子学号登录；忽略旧客户端提交的联系方式，保留历史资料。
    for field in ("parent_name", "parent_phone", "parent_relationship"):
        changes.pop(field, None)
    for field, value in changes.items():
        setattr(profile, field, value.strip() if isinstance(value, str) else value)
    db.flush()
    audit(
        db,
        user.id,
        "student_profile.upsert",
        "case_student_profile",
        profile.id,
        case.id,
        {"fields": list(changes)},
    )
    db.commit()
    db.refresh(profile)
    profile.dorm_managed = managed
    profile.residence_type = student.residence_type if user.role in (ROLE_TEACHER, ROLE_ADMIN, ROLE_DEYU_DIRECTOR) else None
    return profile


@router.put("/{case_id}/admin-status", response_model=StudentCaseOut)
def admin_change_case_status(
    case_id: int, body: AdminCaseStatusChange,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_ADMIN])),
):
    from app.services.student_case_service import snapshot_payload
    case = db.query(StudentCase).filter(StudentCase.id == case_id).with_for_update().first()
    if case is None:
        raise HTTPException(status_code=404, detail="学生总案不存在")
    if case.status != body.expected_status:
        raise HTTPException(status_code=409, detail="档案状态已变化，请刷新后重新调整")
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(status_code=400, detail="请填写调整原因")
    if case.status == body.target_status:
        raise HTTPException(status_code=409, detail="目标状态与当前状态相同")
    old_status = case.status
    # 状态维护不切换教学阶段版本，避免任务积分被分到新阶段；操作前内容存入审计快照。
    before = snapshot_payload(db, case)
    now = datetime.now(timezone.utc)
    for review in db.query(CaseReview).filter(
        CaseReview.student_case_id == case.id,
        CaseReview.workflow_status.in_(["open", "resubmitted"]),
    ).all():
        review.workflow_status = "closed"
        review.resolved_at = now
    case.status = body.target_status
    if body.target_status == CASE_STATUS_REVISION_REQUIRED:
        # 管理员退回也建立整改事项，保证班主任完成整改后仍可正常重新送审。
        db.add(CaseReview(student_case_id=case.id, review_level="school", reviewer_id=user.id,
                          decision="changes_requested", problem=reason, corrective_action=reason,
                          workflow_status="open", visibility="internal", assigned_to=case.owner_teacher_id, target_version=case.version))
    audit(db, user.id, "case.admin_status_changed", "student_case", case.id, case.id,
          {"from": old_status, "to": case.status, "reason": reason, "version": case.version, "snapshot": before})
    db.commit()
    db.refresh(case)
    return _case_out(db, case)


@router.post("/{case_id}/transition", response_model=StudentCaseOut)
def change_case_status(
    case_id: int,
    body: StudentCaseTransition,
    db: Session = Depends(get_db),
    user: User = Depends(_case_maintainer),
):
    case = require_case_access(db, case_id, user, write=True)
    require_case_manager(db, case, user)
    if case.status == CASE_STATUS_PENDING_CONFIRMATION and body.target_status == "executing":
        raise HTTPException(status_code=403, detail="方案须由德育主任审查通过后才能进入执行")
    if case.status == CASE_STATUS_ADJUSTED and body.target_status == "executing":
        # 阶段复盘调整须经德育主任审核通过后才能发布进入执行，班主任不可直发。
        raise HTTPException(status_code=403, detail="复盘调整须经德育主任审核通过后才能发布，请先提交德育审核")
    if case.status == CASE_STATUS_REVISION_REQUIRED and body.target_status == CASE_STATUS_PENDING_CONFIRMATION:
        returned_review = (
            db.query(CaseReview)
            .filter_by(
                student_case_id=case.id,
                decision="changes_requested",
                workflow_status="open",
                assigned_to=user.id,
            )
            .filter(CaseReview.review_level.in_(["deyu", "school"]))
            .order_by(CaseReview.reviewed_at.desc())
            .first()
        )
        if returned_review is None:
            raise HTTPException(status_code=409, detail="未找到需要重新提交的德育退回意见")
        returned_review.workflow_status = "resubmitted"
        returned_review.resubmitted_at = datetime.now(timezone.utc)
        audit(
            db,
            user.id,
            "deyu_review.resubmit",
            "case_review",
            returned_review.id,
            case.id,
            {"reason": body.reason, "target_version": returned_review.target_version},
        )
    transition_case(db, case, body.target_status, user, body.reason)
    db.commit()
    db.refresh(case)
    return _case_out(db, case)


@router.get("/{case_id}/versions", response_model=list[CaseVersionOut])
def list_case_versions(
    case_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    case = require_case_access(db, case_id, user)
    versions = db.query(CaseVersion).filter_by(student_case_id=case_id).order_by(CaseVersion.version.desc()).all()
    if user.role not in (ROLE_PARENT, ROLE_STUDENT):
        return versions
    result = []
    for version in versions:
        # 历史快照同样遵守家长端可见性，复制后脱敏，不能修改已保存的版本。
        snapshot = deepcopy(version.snapshot)
        if not isinstance(snapshot, dict) or snapshot.get("case", {}).get("status") not in PARENT_VISIBLE_STATUSES:
            continue
        snapshot["reviews"] = []
        snapshot["guardian_accounts"] = []
        if isinstance(snapshot.get("student_profile"), dict):
            for field in ("parent_phone", "allergy_history", "underlying_conditions", "other_health_notes"):
                snapshot["student_profile"][field] = ""
        result.append({
            **{column.name: getattr(version, column.name) for column in CaseVersion.__table__.columns},
            "snapshot": snapshot,
        })
    if result:
        student = db.get(User, case.student_id)
        record_family_access(db, user, "view", f"生涯学案 · 档案 #{case.id}",
                             student_id=case.student_id, student_name=student.name if student else None)
    return result


@router.get("/{case_id}/weekly-points")
def case_weekly_points(
    case_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """单个档案本周积分（周一~周日）：与积分周报同口径，供档案详情页展示本周积分获取数量。"""
    from datetime import timedelta

    from app.schemas.case_points import WeeklyPointsOut
    from app.services.case_points_service import (
        _capped_earned,
        _checkin_log_date,
        current_week_label,
        parse_week_label,
    )

    case = require_case_access(db, case_id, user)
    week_label = current_week_label()
    start, end = parse_week_label(week_label)
    tasks = db.query(CaseTask).filter_by(student_case_id=case.id).all()
    task_map = {t.id: t for t in tasks}
    earned = 0.0
    per_subject_earned: dict[str, float] = {}
    checkin_count = 0
    if task_map:
        rows = db.query(TaskCheckin).filter(TaskCheckin.task_id.in_(list(task_map))).all()
        # 同一任务同一天仅取最新一条，不重复计分
        seen: dict[tuple[int, date], TaskCheckin] = {}
        for row in rows:
            log_date = _checkin_log_date(row)
            if log_date is None or not (start <= log_date <= end):
                continue
            key = (row.task_id, log_date)
            prev = seen.get(key)
            if prev is None or (row.checked_in_at and prev.checked_in_at and row.checked_in_at > prev.checked_in_at):
                seen[key] = row
        deduped = [(task_map[task_id], row, log_date) for (task_id, log_date), row in seen.items() if task_id in task_map]
        checkin_count = len(deduped)
        if deduped:
            earned, per_subject_earned, _ = _capped_earned(deduped)
    return WeeklyPointsOut(
        week_label=week_label,
        starts_on=start,
        ends_on=end,
        earned_points=earned,
        per_subject_earned=per_subject_earned,
        checkin_count=checkin_count,
    )


@router.put("/{case_id}/subject-plans/{subject}/assignment", response_model=SubjectPlanOut)
def assign_subject_plan(
    case_id: int,
    subject: str,
    body: SubjectPlanAssignment,
    db: Session = Depends(get_db),
    user: User = Depends(_case_maintainer),
):
    case = require_case_access(db, case_id, user, write=True)
    require_case_manager(db, case, user)
    case = db.query(StudentCase).filter_by(id=case_id).populate_existing().with_for_update().one()
    if case.status not in SUBJECT_PLAN_EDIT_STATUSES:
        raise HTTPException(status_code=409, detail="当前状态不能分配入学初评")
    if not subject.strip() or len(subject) > 32 or subject == "德育":
        raise HTTPException(status_code=400, detail="请选择具体学科，德育由班主任维护")
    teacher = db.get(User, body.teacher_id)
    link = db.query(ClassTeacher).filter_by(
        class_id=case.class_id, teacher_id=body.teacher_id, subject=subject, role="subject_teacher"
    ).first() if case.class_id is not None else None
    if link is None or teacher is None or teacher.role not in {ROLE_TEACHER, ROLE_SUBJECT_TEACHER} or teacher.status != "active":
        raise HTTPException(status_code=400, detail="只能分配给本班该科已关联且启用的任课老师")
    plan = db.query(SubjectPlan).filter_by(student_case_id=case_id, subject=subject).with_for_update().first()
    previous_teacher_id = plan.teacher_id if plan else None
    if plan is None:
        plan = SubjectPlan(student_case_id=case_id, subject=subject, teacher_id=teacher.id)
        db.add(plan)
    plan.teacher_id = teacher.id
    plan.teacher_name = teacher.name
    db.flush()
    audit(db, user.id, "subject_plan.assigned", "subject_plan", plan.id, case.id,
          {"subject": subject, "previous_teacher_id": previous_teacher_id, "teacher_id": teacher.id})
    db.commit()
    db.refresh(plan)
    return plan


@router.put("/{case_id}/subject-plans/{subject}", response_model=SubjectPlanOut)
def upsert_subject_plan(
    case_id: int,
    subject: str,
    body: SubjectPlanUpsert,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_TEACHER, ROLE_CONSULTANT, ROLE_SUBJECT_TEACHER])),
):
    if body.subject != subject:
        raise HTTPException(status_code=400, detail="路径学科与请求内容不一致")
    case = require_case_access(db, case_id, user, subject=subject)
    case = db.query(StudentCase).filter_by(id=case_id).populate_existing().with_for_update().one()
    plan = db.query(SubjectPlan).filter_by(student_case_id=case_id, subject=subject).with_for_update().first()
    manager = (user.role == ROLE_TEACHER and is_head_teacher(db, case.class_id, user.id)) or can_consultant_manage(db, case, user)
    if not manager:
        if plan is None or plan.subject == "德育" or plan.teacher_id != user.id:
            raise HTTPException(status_code=403, detail="只能填写已分配给本人的入学初评科目")
        if body.teacher_id != plan.teacher_id or body.teacher_name.strip() not in {"", plan.teacher_name, user.name}:
            raise HTTPException(status_code=403, detail="任课老师不能变更初评负责人")
        body.teacher_name = user.name
    if case.status not in SUBJECT_PLAN_EDIT_STATUSES:
        raise HTTPException(status_code=409, detail="当前状态不能修改学科方案")
    save_detail = {"subject": subject, "has_content": any(
        (getattr(body, field) or "").strip() for field in (
            "problem_location", "cause_analysis", "struggle_goal", "gaokao_requirement", "reinforcement",
        )
    )}
    if not manager:
        # 填写内容不经过姓名反查或班级关系同步，避免同名账号导致负责人变化。
        for field, value in body.model_dump().items():
            setattr(plan, field, value)
        db.flush()
        audit(db, user.id, "subject_plan.upsert", "subject_plan", plan.id, case.id, save_detail)
        db.commit()
        db.refresh(plan)
        return plan
    # 旧客户端把班主任 ID 当作任课 ID；姓名需解析到真实账号后才能授予班级权限。
    if plan is not None and body.teacher_id == case.owner_teacher_id and not body.teacher_name.strip():
        assigned_teacher = db.get(User, plan.teacher_id)
        if assigned_teacher is not None and assigned_teacher.role == ROLE_SUBJECT_TEACHER:
            body.teacher_id = plan.teacher_id
            body.teacher_name = plan.teacher_name
    teacher_name = body.teacher_name.strip()
    teacher = db.get(User, body.teacher_id)
    # 明确账号且姓名一致时保留 ID，兼课班主任与任课老师同名也不能被全局反查改派。
    if teacher_name and not (teacher is not None and teacher.name == teacher_name and teacher.role in {ROLE_TEACHER, ROLE_SUBJECT_TEACHER}):
        matches = db.query(User).filter_by(role=ROLE_SUBJECT_TEACHER, name=teacher_name).all()
        if len(matches) > 1:
            raise HTTPException(status_code=409, detail="存在同名任课老师，请由管理员明确班级任课关联")
        if matches:
            teacher = matches[0]
            body.teacher_id = teacher.id
        elif teacher is not None and teacher.role == ROLE_SUBJECT_TEACHER and teacher.name != teacher_name:
            raise HTTPException(status_code=400, detail="任课老师姓名与账号不一致")
    body.teacher_name = teacher_name
    if plan is None:
        plan = SubjectPlan(student_case_id=case_id, **body.model_dump())
        db.add(plan)
    else:
        for field, value in body.model_dump().items():
            setattr(plan, field, value)
    # 自动同步 class_teachers：确保该任课老师与班级关联（无班级档案暂不同步，入班后由班主任维护）
    if teacher is not None and teacher.role == ROLE_SUBJECT_TEACHER and case.class_id is not None:
        exists = db.query(ClassTeacher).filter_by(
            class_id=case.class_id, teacher_id=body.teacher_id, subject=subject
        ).first()
        if not exists:
            db.add(ClassTeacher(
                class_id=case.class_id,
                teacher_id=body.teacher_id,
                role="subject_teacher",
                subject=subject,
            ))
    db.flush()
    audit(db, user.id, "subject_plan.upsert", "subject_plan", plan.id, case.id, save_detail)
    db.commit()
    db.refresh(plan)
    return plan


@router.get("/{case_id}/subject-suggestions", response_model=list[SubjectSuggestionOut])
def list_subject_suggestions(case_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    require_case_access(db, case_id, user)
    query = db.query(SubjectSuggestion).filter_by(student_case_id=case_id)
    if user.role == ROLE_TEACHER and not is_head_teacher(db, db.get(StudentCase, case_id).class_id, user.id):
        query = query.filter(SubjectSuggestion.teacher_id == user.id)
    if user.role == ROLE_SUBJECT_TEACHER:
        query = query.filter(SubjectSuggestion.teacher_id == user.id)
    return query.order_by(SubjectSuggestion.created_at.desc()).all()


@router.post("/{case_id}/subject-suggestions", response_model=SubjectSuggestionOut)
def create_subject_suggestion(case_id: int, body: SubjectSuggestionCreate, db: Session = Depends(get_db), user: User = Depends(_suggestion_author)):
    case = require_case_access(db, case_id, user)
    if user.role == ROLE_TEACHER and is_head_teacher(db, case.class_id, user.id):
        raise HTTPException(status_code=403, detail="班主任请直接维护学科方案")
    if body.subject not in teacher_subjects(db, case.class_id, user.id):
        raise HTTPException(status_code=403, detail="无权对该学科提出建议")
    suggestion = SubjectSuggestion(student_case_id=case_id, teacher_id=user.id, **body.model_dump())
    db.add(suggestion)
    db.commit()
    db.refresh(suggestion)
    return suggestion


@router.post("/{case_id}/goals", response_model=CaseGoalOut)
def create_goal(
    case_id: int,
    body: CaseGoalCreate,
    db: Session = Depends(get_db),
    user: User = Depends(_case_maintainer),
):
    case = require_case_access(db, case_id, user, write=True, subject=body.subject)
    require_case_manager(db, case, user)
    if case.status in {CASE_STATUS_PENDING_CONFIRMATION, CASE_STATUS_ADJUSTED}:
        raise HTTPException(status_code=409, detail="德育审查/复盘送审期间不能新增目标，请先撤回或等待审查意见")
    goal = CaseGoal(student_case_id=case_id, **body.model_dump())
    db.add(goal)
    db.flush()
    audit(db, user.id, "goal.create", "case_goal", goal.id, case.id)
    db.commit()
    db.refresh(goal)
    return goal


@router.post("/{case_id}/tasks", response_model=CaseTaskOut)
def create_task(
    case_id: int,
    body: CaseTaskCreate,
    db: Session = Depends(get_db),
    user: User = Depends(_case_maintainer),
):
    case = require_case_access(db, case_id, user, write=True, subject=body.subject)
    require_case_manager(db, case, user)
    if case.status in {CASE_STATUS_PENDING_CONFIRMATION, CASE_STATUS_ADJUSTED}:
        raise HTTPException(status_code=409, detail="德育审查期间不能修改任务，请先撤回或等待审查意见")
    if case.status == "archived":
        raise HTTPException(status_code=409, detail="已归档方案不能新增任务")
    # 阶段归属：任务创建时快照总案当前版本，阶段即版本
    payload = body.model_dump()
    payload['points'] = 1
    if body.cadence != 'weekly':
        payload['weekly_times'] = None
    task = CaseTask(student_case_id=case_id, created_by=user.id, version=case.version, **payload)
    db.add(task)
    db.flush()
    audit(db, user.id, "task.create", "case_task", task.id, case.id)
    from app.services.case_points_service import recompute_stage_completion as _recompute

    _recompute(db, case, recorded_by=user.id)
    db.commit()
    db.refresh(task)
    return task


@router.put("/{case_id}/tasks/{task_id}", response_model=CaseTaskOut)
def update_task(
    case_id: int,
    task_id: int,
    body: CaseTaskCreate,
    db: Session = Depends(get_db),
    user: User = Depends(_case_maintainer),
):
    task = db.get(CaseTask, task_id)
    if task is None or task.student_case_id != case_id:
        raise HTTPException(status_code=404, detail="任务不存在")
    case = require_case_access(db, case_id, user, write=True, subject=body.subject)
    require_case_manager(db, case, user)
    if case.status in {CASE_STATUS_PENDING_CONFIRMATION, CASE_STATUS_ADJUSTED}:
        raise HTTPException(status_code=409, detail="德育审查期间不能修改任务，请先撤回或等待审查意见")
    if case.status == "archived":
        raise HTTPException(status_code=409, detail="已归档方案不能修改任务")
    # 周任务创建后锁定：仅草稿或德育退回整改状态可改，其余修改需向德育主任申请（退回整改后方可调整）。
    if task.cadence == "weekly" and case.status not in {CASE_STATUS_DRAFT, CASE_STATUS_REVISION_REQUIRED}:
        raise HTTPException(status_code=403, detail="周任务已锁定，如需调整请向德育主任申请（退回整改后可改）")
    data = body.model_dump()
    data['points'] = 1
    if body.cadence != 'weekly':
        data['weekly_times'] = None
    for field, value in data.items():
        setattr(task, field, value)
    audit(db, user.id, "task.update", "case_task", task.id, case.id)
    from app.services.case_points_service import recompute_stage_completion as _recompute_task

    _recompute_task(db, case, recorded_by=user.id)
    db.commit()
    db.refresh(task)
    return task


@router.post("/tasks/{task_id}/checkins", response_model=TaskCheckinOut)
def checkin_task(
    task_id: int,
    body: TaskCheckinCreate,
    db: Session = Depends(get_db),
    user: User = Depends(_case_maintainer),
):
    task = db.get(CaseTask, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    case = require_case_access(db, task.student_case_id, user, write=True, subject=task.subject)
    require_case_manager(db, case, user)
    # 执行记录由班主任代为确认录入，student_id 始终指向记录所属学生；
    # earned_points 按任务满分积分 × 完成率折算，log_date 为每日记录日期。
    from datetime import date as _date

    from app.services.case_points_service import earned_of as _earned_of
    from app.services.case_points_service import recompute_stage_completion as _recompute_checkin

    checkin = TaskCheckin(
        task_id=task.id,
        student_id=case.student_id,
        completion_rate=body.completion_rate,
        self_check=body.self_check,
        earned_points=_earned_of(task.points or 0, body.completion_rate),
        log_date=body.log_date or _date.today(),
    )
    db.add(checkin)
    if body.completion_rate == 100:
        task.status = "completed"
    elif body.completion_rate > 0:
        task.status = "in_progress"
    db.flush()
    audit(db, user.id, "task.checkin", "task_checkin", checkin.id, case.id, {"rate": body.completion_rate})
    _recompute_checkin(db, case, recorded_by=user.id)
    db.commit()
    db.refresh(checkin)
    return checkin


@router.post("/{case_id}/reviews", response_model=CaseReviewOut)
def create_review(
    case_id: int,
    body: CaseReviewCreate,
    db: Session = Depends(get_db),
    user: User = Depends(_staff),
):
    case = require_case_access(db, case_id, user, write=False, subject=body.subject)
    if body.review_level == "deyu":
        raise HTTPException(status_code=400, detail="德育方案审查请使用审查通过或退回修改操作")
    # 权限：校长 -> school/principal；德育主任 -> deyu；班主任 -> head_teacher/subject
    if body.review_level in {"school", "principal"} and user.role != ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="校级/校长督查仅校长可提交")
    if body.review_level == "deyu" and user.role != ROLE_DEYU_DIRECTOR:
        raise HTTPException(status_code=403, detail="德育督查仅德育主任可提交")
    if body.review_level not in {"school", "principal", "deyu"}:
        require_case_manager(db, case, user)
    review = CaseReview(student_case_id=case_id, reviewer_id=user.id, **body.model_dump())
    db.add(review)
    db.flush()
    audit(db, user.id, "review.create", "case_review", review.id, case.id, {"level": body.review_level})
    db.commit()
    db.refresh(review)
    return review


@router.post("/{case_id}/deyu-review", response_model=CaseReviewOut)
def decide_deyu_review(
    case_id: int,
    body: DeyuReviewDecision,
    db: Session = Depends(get_db),
    user: User = Depends(_deyu_director),
):
    """德育主任审查班主任方案；通过后发布执行，退回后生成班主任整改待办。"""
    case = require_case_access(db, case_id, user, write=False, subject=body.subject)
    if case.status != CASE_STATUS_PENDING_CONFIRMATION:
        raise HTTPException(status_code=409, detail="仅待德育审查的方案可以执行审查决定")

    now = datetime.now(timezone.utc)
    if body.decision == "changes_requested":
        if not body.problem.strip() or not body.corrective_action.strip() or body.correction_due_on is None:
            raise HTTPException(status_code=400, detail="退回修改必须填写问题、具体修改要求和整改截止日期")
        workflow_status = "open"
        assigned_to = case.owner_teacher_id
        resolved_at = None
        transition_target = CASE_STATUS_REVISION_REQUIRED
        transition_reason = body.corrective_action.strip()
    else:
        # 复审通过时关闭本轮所有已重新提交的退回意见，同时保留每轮审查原文。
        previous_returns = db.query(CaseReview).filter(
            CaseReview.student_case_id == case.id,
            CaseReview.review_level.in_(["deyu", "school"]),
            CaseReview.decision == "changes_requested",
            CaseReview.workflow_status.in_(["open", "resubmitted"]),
        ).all()
        for returned_review in previous_returns:
            returned_review.workflow_status = "closed"
            returned_review.resolved_at = now
        workflow_status = "closed"
        assigned_to = None
        resolved_at = now
        transition_target = "executing"
        transition_reason = body.corrective_action.strip() or "德育主任审查通过"

    review = CaseReview(
        student_case_id=case.id,
        review_level="deyu",
        subject=body.subject.strip(),
        reviewer_id=user.id,
        problem=body.problem.strip(),
        corrective_action=body.corrective_action.strip(),
        correction_due_on=body.correction_due_on,
        decision=body.decision,
        workflow_status=workflow_status,
        target_version=case.version,
        assigned_to=assigned_to,
        visibility="internal",
        resolved_at=resolved_at,
    )
    db.add(review)
    db.flush()
    audit(
        db,
        user.id,
        "deyu_review.decide",
        "case_review",
        review.id,
        case.id,
        {
            "decision": body.decision,
            "assigned_to": assigned_to,
            "target_version": case.version,
        },
    )
    transition_case(db, case, transition_target, user, transition_reason)
    db.commit()
    db.refresh(review)
    return review


@router.post("/{case_id}/tasks/{task_id}/change-request", response_model=CaseReviewOut)
def request_task_change(
    case_id: int,
    task_id: int,
    body: TaskChangeRequestCreate,
    db: Session = Depends(get_db),
    user: User = Depends(_case_maintainer),
):
    """班主任申请修改已锁定的周任务：生成待德育审批的申请单，不直接改任务。"""
    task = db.get(CaseTask, task_id)
    if task is None or task.student_case_id != case_id:
        raise HTTPException(status_code=404, detail="任务不存在")
    case = require_case_access(db, case_id, user, write=True, subject=task.subject)
    require_case_manager(db, case, user)
    if (task.cadence or "") != "weekly":
        raise HTTPException(status_code=400, detail="仅周任务需要申请修改，日/月任务可直接编辑")
    if case.status in {CASE_STATUS_DRAFT, CASE_STATUS_REVISION_REQUIRED}:
        raise HTTPException(status_code=400, detail="当前可直接修改任务，无需申请")
    existing = (
        db.query(CaseReview)
        .filter(CaseReview.task_id == task.id, CaseReview.workflow_status == "open")
        .first()
    )
    if existing is not None:
        raise HTTPException(status_code=409, detail="该任务已有待审批的修改申请，请等待德育主任处理")
    review = CaseReview(
        student_case_id=case.id,
        task_id=task.id,
        review_level="head_teacher",
        subject=task.subject or "",
        reviewer_id=user.id,
        problem=f"\u3010\u5468\u4efb\u52a1\u4fee\u6539\u7533\u8bf7\u3011{task.title}\uff08\u6bcf\u5468{task.weekly_times or '-'}\u6b21\uff09",
        corrective_action=body.reason.strip(),
        decision="",
        workflow_status="open",
        target_version=case.version,
        visibility="shared",
    )
    db.add(review)
    db.flush()
    audit(
        db, user.id, "task.change_request", "case_review", review.id, case.id,
        {"task_id": task.id, "reason": body.reason.strip()},
    )
    db.commit()
    db.refresh(review)
    return review


@router.get("/tasks/change-requests", response_model=list[TaskChangeRequestOut])
def list_task_change_requests(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_ADMIN, ROLE_DEYU_DIRECTOR])),
):
    """德育主任/管理员查看待审批的周任务修改申请。"""
    rows = (
        db.query(CaseReview)
        .filter(CaseReview.task_id.isnot(None), CaseReview.workflow_status == "open")
        .order_by(CaseReview.reviewed_at.desc())
        .all()
    )
    result = []
    for r in rows:
        case = db.get(StudentCase, r.student_case_id)
        task = db.get(CaseTask, r.task_id) if r.task_id else None
        student = db.get(User, case.student_id) if case else None
        cls = db.get(Class, case.class_id) if case and case.class_id is not None else None
        result.append(TaskChangeRequestOut(
            id=r.id,
            case_id=r.student_case_id,
            student_id=case.student_id if case else None,
            student_name=student.name if student else None,
            class_id=case.class_id if case else None,
            class_name=cls.name if cls else None,
            task_id=r.task_id,
            task_title=task.title if task else "",
            subject=r.subject or "",
            reason=r.corrective_action or "",
            reviewer_id=r.reviewer_id,
            reviewed_at=r.reviewed_at,
        ))
    return result


@router.post("/reviews/{review_id}/decide", response_model=CaseReviewOut)
def decide_task_change(
    review_id: int,
    body: TaskChangeDecide,
    db: Session = Depends(get_db),
    user: User = Depends(_deyu_director),
):
    """德育主任审批周任务修改申请：同意则档案退回整改（解锁任务），驳回则维持锁定。"""
    review = db.get(CaseReview, review_id)
    if review is None or review.task_id is None or review.workflow_status != "open":
        raise HTTPException(status_code=404, detail="待审批的修改申请不存在")
    require_case_access(db, review.student_case_id, user, write=False)
    now = datetime.now(timezone.utc)
    if body.comment.strip():
        review.recheck_result = body.comment.strip()
    if body.decision == "approved":
        case = db.get(StudentCase, review.student_case_id)
        if case is not None:
            case.status = CASE_STATUS_REVISION_REQUIRED
        review.decision = "approved"
        review.workflow_status = "closed"
        review.resolved_at = now
        audit(
            db, user.id, "task.change_approve", "case_review", review.id,
            review.student_case_id, {"task_id": review.task_id},
        )
    else:
        review.decision = "rejected"
        review.workflow_status = "closed"
        review.resolved_at = now
        audit(
            db, user.id, "task.change_reject", "case_review", review.id,
            review.student_case_id, {"task_id": review.task_id},
        )
    db.commit()
    db.refresh(review)
    return review


# ---------------------------------------------------------------------------
# 打卡附件上传
# ---------------------------------------------------------------------------

ALLOWED_ATTACHMENT_TYPES = {"image"}
ALLOWED_ATTACHMENT_MIMES = {"image/png", "image/jpeg", "image/gif", "image/webp"}


def _validate_attachment(data: bytes, content_type: str) -> None:
    """校验打卡附件：大小 + 文件类型。"""
    if len(data) > settings.max_upload_bytes:
        limit_mb = settings.max_upload_bytes // (1024 * 1024)
        raise HTTPException(status_code=413, detail=f"附件不能超过 {limit_mb} MB")
    if content_type not in ALLOWED_ATTACHMENT_MIMES:
        raise HTTPException(status_code=400, detail="仅支持 PNG、JPEG、GIF 或 WebP 图片")
    image_signatures = (
        data.startswith(b"\x89PNG\r\n\x1a\n"),
        data.startswith(b"\xff\xd8\xff"),
        data.startswith((b"GIF87a", b"GIF89a")),
        len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP",
    )
    if not any(image_signatures):
        raise HTTPException(status_code=400, detail="文件内容与声明的图片类型不匹配")


@router.post("/task-checkins/{checkin_id}/attachments")
def upload_checkin_attachment(
    checkin_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(_case_maintainer),
):
    """为打卡记录上传照片附件（总案维护人可操作：班主任，或入班前暂代维护的咨询老师）。"""
    checkin = db.get(TaskCheckin, checkin_id)
    if checkin is None:
        raise HTTPException(status_code=404, detail="打卡记录不存在")
    task = db.get(CaseTask, checkin.task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="关联任务不存在")
    case = require_case_access(db, task.student_case_id, user, write=True, subject=task.subject)
    require_case_manager(db, case, user)
    # 读取并校验文件
    data = file.file.read(settings.max_upload_bytes + 1)
    if not data:
        raise HTTPException(status_code=400, detail="上传文件为空")
    content_type = file.content_type or "application/octet-stream"
    _validate_attachment(data, content_type)
    # 上传到存储
    ext = ".png"
    if "jpeg" in content_type:
        ext = ".jpg"
    elif "gif" in content_type:
        ext = ".gif"
    elif "webp" in content_type:
        ext = ".webp"
    from app.storage import upload_bytes, presigned_url

    object_name = upload_bytes(data, content_type, ext)
    # 追加到打卡附件列表
    attachments = list(checkin.attachments or [])
    attachment = {
        "object_name": object_name,
        "filename": file.filename or f"photo{ext}",
        "content_type": content_type,
        "size": len(data),
    }
    attachments.append(attachment)
    checkin.attachments = attachments
    db.flush()
    audit(db, user.id, "checkin.attach", "task_checkin", checkin.id, case.id, {"filename": attachment["filename"]})
    db.commit()
    # 返回带 URL 的附件信息
    attachment["url"] = presigned_url(object_name)
    return attachment


@router.get("/task-checkins/{checkin_id}/attachments")
def list_checkin_attachments(
    checkin_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """查看打卡记录的附件列表。"""
    checkin = db.get(TaskCheckin, checkin_id)
    if checkin is None:
        raise HTTPException(status_code=404, detail="打卡记录不存在")
    task = db.get(CaseTask, checkin.task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="关联任务不存在")
    require_case_access(db, task.student_case_id, user, write=False, subject=task.subject)
    from app.storage import presigned_url

    attachments = list(checkin.attachments or [])
    for att in attachments:
        att["url"] = presigned_url(att.get("object_name", ""))
    return attachments


@router.get("/task-checkins/{checkin_id}/attachments/{attachment_index}")
def read_checkin_attachment(
    checkin_id: int,
    attachment_index: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """读取单张打卡照片；按打卡所属档案校验，不能借对象名跨档案访问。"""
    checkin = db.get(TaskCheckin, checkin_id)
    if checkin is None:
        raise HTTPException(status_code=404, detail="打卡记录不存在")
    task = db.get(CaseTask, checkin.task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="关联任务不存在")
    require_case_access(db, task.student_case_id, user, write=False, subject=task.subject)
    attachments = list(checkin.attachments or [])
    if attachment_index < 0 or attachment_index >= len(attachments):
        raise HTTPException(status_code=404, detail="附件不存在")
    object_name = attachments[attachment_index].get("object_name", "")
    if not object_name:
        raise HTTPException(status_code=404, detail="附件缺少存储标识")
    from app.storage import download_bytes

    try:
        # 读取为受控响应，而不是让前端跟随外部预签名重定向；这样浏览器始终走同一鉴权链路。
        data = download_bytes(object_name)
    except Exception as remote_error:
        # 旧打卡照片曾写入本机存储，后续切换至 OSS 后远端可能没有历史对象。
        # 仅在已通过档案权限校验后才回退到本地副本，避免丢失既有业务证据。
        from app.storage.local import LocalStorage

        try:
            return LocalStorage().file_response(object_name)
        except HTTPException:
            raise HTTPException(status_code=404, detail="附件文件不存在") from remote_error
    return Response(content=data, media_type=attachments[attachment_index].get("content_type") or "application/octet-stream")
