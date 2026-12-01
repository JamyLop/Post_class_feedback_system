"""月考成绩 API：单条录入、批量录入、查询、修改、删除与趋势。"""

from datetime import date, datetime
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import and_, func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import get_current_user, require_roles
from app.core.database import get_db
from app.services.family_access import record_family_list
from app.services.supervision_scope import supervised_class_ids
from app.core.pagination import MAX_LIMIT
from app.models.class_ import Class, ClassStudent, ClassTeacher, StudentConsultant, StudentGuardian
from app.models.user import ROLE_ADMIN, ROLE_CONSULTANT, ROLE_DEYU_DIRECTOR, ROLE_PARENT, ROLE_STUDENT, ROLE_SUBJECT_TEACHER, ROLE_TEACHER, User
from app.models.weekly_score import WeeklyTestScore, WeeklyScoreEvaluation
from app.schemas.weekly_score import (
    ClassWeeklySummary,
    MonthlyExamOverview,
    MonthlyExamEntryScope,
    WeeklyScoreEvaluationSave,
    WeeklyTestScoreBatchCreate,
    WeeklyTestScoreCreate,
    WeeklyTestScoreOut,
    WeeklyTestScoreUpdate,
    WeeklyTestTrendPoint,
)

router = APIRouter(tags=["monthly-exam-scores"])


def _enrich(row: WeeklyTestScore, db: Session, user: User) -> dict:
    data = WeeklyTestScoreOut.model_validate(row).model_dump()
    stu = db.get(User, row.student_id)
    cls = db.get(Class, row.class_id)
    data["student_name"] = stu.name if stu else None
    data["class_name"] = cls.name if cls else None
    data["can_evaluate"] = _evaluation_role(db, row, user) is not None
    data["can_edit"] = _can_write_score(db, row.class_id, row.subject, user)
    data["can_delete"] = _can_manage_class(db, row.class_id, user)
    return data


def _evaluation_role(db: Session, row: WeeklyTestScore, user: User) -> str | None:
    if user.role not in (ROLE_TEACHER, ROLE_SUBJECT_TEACHER):
        return None
    cls = db.get(Class, row.class_id)
    relations = db.query(ClassTeacher).filter_by(class_id=row.class_id, teacher_id=user.id).all()
    if cls and (cls.teacher_id == user.id or any(r.role == "head_teacher" for r in relations)):
        return "head_teacher"
    if any(r.role == "subject_teacher" and r.subject == row.subject for r in relations):
        return "subject_teacher"
    return None


def _can_manage_class(db: Session, class_id: int, user: User) -> bool:
    if user.role == ROLE_ADMIN:
        return True
    if user.role != ROLE_TEACHER:
        return False
    cls = db.get(Class, class_id)
    if cls is None:
        return False
    if cls.teacher_id == user.id:
        return True
    return db.query(ClassTeacher).filter_by(class_id=class_id, teacher_id=user.id, role="head_teacher").first() is not None


def _can_write_score(db: Session, class_id: int, subject: str, user: User) -> bool:
    if _can_manage_class(db, class_id, user):
        return True
    if user.role not in (ROLE_TEACHER, ROLE_SUBJECT_TEACHER):
        return False
    # 注册科目及主管身份不授予录入权，必须匹配实际班级任课关系。
    return db.query(ClassTeacher).filter_by(
        class_id=class_id, teacher_id=user.id, role="subject_teacher", subject=subject,
    ).first() is not None


def _check_can_write(db: Session, class_id: int, subject: str, user: User):
    if not _can_write_score(db, class_id, subject, user):
        raise HTTPException(status_code=403, detail="无权录入该班级该科目的月考成绩")


def _verify_membership(db: Session, student_id: int, class_id: int):
    if db.query(ClassStudent).filter_by(class_id=class_id, student_id=student_id).first() is None:
        raise HTTPException(status_code=409, detail="学生不属于该班级")


def _filter_scope(query, db: Session, user: User):
    if user.role in (ROLE_ADMIN, ROLE_DEYU_DIRECTOR):
        # 德育主任与校长同为全局督查角色，可查看全校月考。
        return query
    if user.role == ROLE_CONSULTANT:
        # 咨询老师仅可见自己关联学生的月考。
        student_ids = [r.student_id for r in db.query(StudentConsultant).filter_by(consultant_id=user.id).all()]
        if not student_ids:
            return query.filter(WeeklyTestScore.id == -1)
        return query.filter(WeeklyTestScore.student_id.in_(student_ids))
    if user.role in (ROLE_TEACHER, ROLE_SUBJECT_TEACHER):
        # 任课账号仅能读取自己任教班级的对应学科，所有月考读取接口共用此边界。
        relations = db.query(ClassTeacher).filter_by(teacher_id=user.id).all()
        scopes = [and_(WeeklyTestScore.class_id == r.class_id, WeeklyTestScore.subject == r.subject)
                  for r in relations if r.role == "subject_teacher" and r.subject]
        head_ids = [r.id for r in db.query(Class).filter_by(teacher_id=user.id).all()]
        head_ids += [r.class_id for r in relations if r.role == "head_teacher"]
        if head_ids:
            scopes.append(WeeklyTestScore.class_id.in_(head_ids))
        if user.role == ROLE_TEACHER:
            from app.models.class_transfer import ClassTransferItem
            from app.services.class_transfer_service import current_head_student_ids
            scopes.append(and_(WeeklyTestScore.student_id.in_(current_head_student_ids(db, user)),
                db.query(ClassTransferItem.id).filter(
                    ClassTransferItem.student_id == WeeklyTestScore.student_id,
                    ClassTransferItem.source_class_id == WeeklyTestScore.class_id).exists()))
        return query.filter(or_(*scopes)) if scopes else query.filter(WeeklyTestScore.id == -1)
    if user.role == ROLE_STUDENT:
        return query.filter(WeeklyTestScore.student_id == user.id)
    if user.role == ROLE_PARENT:
        student_ids = [r.student_id for r in db.query(StudentGuardian).filter_by(parent_id=user.id).all()]
        if not student_ids:
            return query.filter(WeeklyTestScore.id == -1)
        return query.filter(WeeklyTestScore.student_id.in_(student_ids))
    return query.filter(WeeklyTestScore.id == -1)


@router.get("", response_model=list[WeeklyTestScoreOut])
def list_scores(
    class_id: int | None = Query(default=None),
    student_id: int | None = Query(default=None),
    subject: str | None = Query(default=None),
    exam_month: str | None = Query(default=None, pattern=r"^[0-9]{4}-(?:0[1-9]|1[0-2])$"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(WeeklyTestScore)
    q = _filter_scope(q, db, user).filter(WeeklyTestScore.exam_month.is_not(None))
    if class_id is not None:
        q = q.filter(WeeklyTestScore.class_id == class_id)
    if student_id is not None:
        q = q.filter(WeeklyTestScore.student_id == student_id)
    if subject:
        q = q.filter(WeeklyTestScore.subject == subject)
    if exam_month:
        q = q.filter(WeeklyTestScore.exam_month == exam_month)
    if start_date:
        q = q.filter(WeeklyTestScore.exam_date >= start_date)
    if end_date:
        q = q.filter(WeeklyTestScore.exam_date <= end_date)
    rows = q.order_by(WeeklyTestScore.exam_month.desc(), WeeklyTestScore.exam_date.desc(), WeeklyTestScore.id.desc()).offset(offset).limit(limit).all()
    result = [_enrich(r, db, user) for r in rows]
    record_family_list(db, user, result, offset, "月考成绩列表")
    return result


@router.get("/entry-options", response_model=list[MonthlyExamEntryScope])
def entry_options(
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_ADMIN, ROLE_TEACHER, ROLE_SUBJECT_TEACHER])),
):
    relations = db.query(ClassTeacher).filter_by(teacher_id=user.id).all()
    if user.role == ROLE_ADMIN:
        classes = db.query(Class).all()
    else:
        classes = db.query(Class).filter(or_(
            Class.teacher_id == user.id, Class.id.in_([r.class_id for r in relations]),
        )).all()
    result = []
    for cls in classes:
        all_subjects = _can_manage_class(db, cls.id, user)
        subjects = sorted({r.subject for r in relations
                           if r.class_id == cls.id and r.role == "subject_teacher" and r.subject})
        if all_subjects or subjects:
            result.append(MonthlyExamEntryScope(class_id=cls.id, all_subjects=all_subjects, subjects=subjects))
    return result


@router.get("/overview", response_model=MonthlyExamOverview)
def overview(
    scope: Literal["teaching", "supervision"] = Query(default="teaching"),
    exam_month: str | None = Query(default=None, pattern=r"^[0-9]{4}-(?:0[1-9]|1[0-2])$"),
    class_id: int | None = Query(default=None),
    grade: str | None = Query(default=None),
    subject: str | None = Query(default=None),
    keyword: str = Query(default="", max_length=64),
    limit: int = Query(default=50, ge=1, le=MAX_LIMIT),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_ADMIN, ROLE_DEYU_DIRECTOR, ROLE_TEACHER, ROLE_SUBJECT_TEACHER])),
):
    from app.services.monthly_exam_overview import build_overview

    # 先限定真实任课范围再统计；班级、搜索及分页均不能改变排名基数。
    query = _filter_scope(db.query(WeeklyTestScore), db, user)
    if scope == "supervision":
        # 学段范围在汇总与排名前收窄，不能混入本人跨学段任教的数据。
        query = db.query(WeeklyTestScore).filter(WeeklyTestScore.class_id.in_(supervised_class_ids(db, user)))
    return build_overview(db, user, query, exam_month, class_id, grade, subject, keyword, limit, offset,
                          supervision=scope == "supervision")


@router.get("/overview/export")
def export_overview(
    scope: Literal["teaching", "supervision"] = Query(default="teaching"),
    exam_month: str | None = Query(default=None, pattern=r"^[0-9]{4}-(?:0[1-9]|1[0-2])$"),
    class_id: int | None = Query(default=None),
    grade: str | None = Query(default=None),
    subject: str | None = Query(default=None),
    keyword: str = Query(default="", max_length=64),
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_ADMIN, ROLE_DEYU_DIRECTOR, ROLE_TEACHER, ROLE_SUBJECT_TEACHER])),
):
    from app.services.monthly_exam_export import build_overview_workbook
    from app.services.monthly_exam_overview import build_overview

    query = _filter_scope(db.query(WeeklyTestScore), db, user)
    if scope == "supervision":
        query = db.query(WeeklyTestScore).filter(WeeklyTestScore.class_id.in_(supervised_class_ids(db, user)))
    data = build_overview(db, user, query, exam_month, class_id, grade, subject, keyword, None, 0,
                          supervision=scope == "supervision")
    if not data["exam_month"] or not data["total"]:
        raise HTTPException(status_code=404, detail="当前筛选下暂无可导出的月考成绩")
    content = build_overview_workbook(data)
    filename = f"{data['exam_month']}月考成绩册_{datetime.now().strftime('%Y%m%d')}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}; filename=\"monthly-exam-scores.xlsx\""},
    )


@router.get("/trend", response_model=list[WeeklyTestTrendPoint])
def trend(
    student_id: int = Query(...),
    subject: str | None = Query(default=None),
    exam_month: str | None = Query(default=None, pattern=r"^[0-9]{4}-(?:0[1-9]|1[0-2])$"),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(WeeklyTestScore).filter(WeeklyTestScore.student_id == student_id)
    q = _filter_scope(q, db, user).filter(WeeklyTestScore.exam_month.is_not(None))
    if subject:
        q = q.filter(WeeklyTestScore.subject == subject)
    if exam_month:
        q = q.filter(WeeklyTestScore.exam_month == exam_month)
    rows = q.order_by(WeeklyTestScore.exam_month.asc(), WeeklyTestScore.subject.asc()).all()
    return [WeeklyTestTrendPoint(subject=r.subject, exam_month=r.exam_month, exam_date=r.exam_date, exam_name=r.exam_name, score=r.score, max_score=r.max_score) for r in rows]


@router.get("/class-summary", response_model=list[ClassWeeklySummary])
def class_summary(
    class_id: int = Query(...),
    subject: str | None = Query(default=None),
    exam_month: str | None = Query(default=None, pattern=r"^[0-9]{4}-(?:0[1-9]|1[0-2])$"),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(WeeklyTestScore).filter(WeeklyTestScore.class_id == class_id)
    q = _filter_scope(q, db, user).filter(WeeklyTestScore.exam_month.is_not(None))
    if subject:
        q = q.filter(WeeklyTestScore.subject == subject)
    if exam_month:
        q = q.filter(WeeklyTestScore.exam_month == exam_month)
    if start_date:
        q = q.filter(WeeklyTestScore.exam_date >= start_date)
    if end_date:
        q = q.filter(WeeklyTestScore.exam_date <= end_date)
    # 月份和学科确定同一次月考，录入日期或名称的差异不拆分汇总。
    rows = (
        q.with_entities(
            func.max(WeeklyTestScore.exam_date),
            func.max(WeeklyTestScore.exam_name),
            WeeklyTestScore.subject,
            func.avg(WeeklyTestScore.score),
            func.max(WeeklyTestScore.score),
            func.min(WeeklyTestScore.score),
            func.count(WeeklyTestScore.id),
            WeeklyTestScore.exam_month,
        )
        .group_by(WeeklyTestScore.exam_month, WeeklyTestScore.subject)
        .order_by(WeeklyTestScore.exam_month.desc())
        .all()
    )
    return [
        ClassWeeklySummary(
            exam_date=r[0], exam_name=r[1], subject=r[2], exam_month=r[7],
            avg_score=round(float(r[3] or 0), 2), max_score=float(r[4] or 0),
            min_score=float(r[5] or 0), count=int(r[6]),
        )
        for r in rows
    ]


@router.post("", response_model=WeeklyTestScoreOut)
def create_score(
    body: WeeklyTestScoreCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_ADMIN, ROLE_TEACHER, ROLE_SUBJECT_TEACHER])),
):
    _check_can_write(db, body.class_id, body.subject, user)
    _verify_membership(db, body.student_id, body.class_id)
    if body.score > body.max_score:
        raise HTTPException(status_code=400, detail="得分不能超过满分")
    row = db.query(WeeklyTestScore).filter_by(
        class_id=body.class_id, student_id=body.student_id,
        subject=body.subject, exam_month=body.exam_month,
    ).first()
    if row is None:
        row = WeeklyTestScore(**body.model_dump(), recorded_by=user.id)
        db.add(row)
    else:
        # 保留记录 ID 和各教师评价，重新录入仅更新当月成绩信息。
        for key, value in body.model_dump().items():
            setattr(row, key, value)
        row.recorded_by = user.id
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="该学生该科目当月成绩发生并发更新，请刷新重试") from exc
    return _enrich(row, db, user)


@router.post("/batch", response_model=list[WeeklyTestScoreOut])
def batch_upsert(
    body: WeeklyTestScoreBatchCreate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_ADMIN, ROLE_TEACHER, ROLE_SUBJECT_TEACHER])),
):
    _check_can_write(db, body.class_id, body.subject, user)
    if not body.records:
        raise HTTPException(status_code=400, detail="批量记录不能为空")
    results: list[WeeklyTestScore] = []
    for item in body.records:
        student_id = item.get("student_id")
        score = item.get("score")
        if student_id is None or score is None:
            raise HTTPException(status_code=400, detail="每条记录需包含 student_id 和 score")
        _verify_membership(db, int(student_id), body.class_id)
        try:
            score_val = float(score)
        except Exception:
            raise HTTPException(status_code=400, detail=f"学生 {student_id} 分数格式错误")
        max_score = float(item.get("max_score", body.max_score))
        if score_val > max_score:
            raise HTTPException(status_code=400, detail=f"学生 {student_id} 得分不能超过满分")
        rank = item.get("rank_in_class")
        remark = item.get("remark", "")
        existing = db.query(WeeklyTestScore).filter_by(
            class_id=body.class_id, student_id=student_id, subject=body.subject, exam_month=body.exam_month
        ).first()
        if existing:
            existing.exam_date = body.exam_date
            existing.score = score_val
            existing.max_score = max_score
            existing.rank_in_class = rank
            existing.remark = remark or ""
            existing.exam_name = body.exam_name or existing.exam_name
            existing.recorded_by = user.id
            results.append(existing)
        else:
            row = WeeklyTestScore(
                class_id=body.class_id, student_id=student_id, subject=body.subject,
                exam_date=body.exam_date, exam_month=body.exam_month, exam_name=body.exam_name, score=score_val,
                max_score=max_score, rank_in_class=rank, remark=remark or "", recorded_by=user.id
            )
            db.add(row)
            results.append(row)
    try:
        db.commit()
        for r in results:
            db.refresh(r)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="批量保存冲突") from exc
    return [_enrich(r, db, user) for r in results]


@router.put("/{score_id}", response_model=WeeklyTestScoreOut)
def update_score(
    score_id: int,
    body: WeeklyTestScoreUpdate,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_ADMIN, ROLE_TEACHER, ROLE_SUBJECT_TEACHER])),
):
    row = db.get(WeeklyTestScore, score_id)
    if row is None:
        raise HTTPException(status_code=404, detail="成绩记录不存在")
    _check_can_write(db, row.class_id, row.subject, user)
    changes = body.model_dump(exclude_none=True)
    # 修改科目必须同时拥有原科目及目标科目权限，避免借改科目越权。
    if "subject" in changes:
        _check_can_write(db, row.class_id, changes["subject"], user)
    if "exam_date" in changes and "exam_month" not in changes:
        changes["exam_month"] = changes["exam_date"].strftime("%Y-%m")
    if "score" in changes or "max_score" in changes:
        new_score = changes.get("score", row.score)
        new_max = changes.get("max_score", row.max_score)
        if new_score > new_max:
            raise HTTPException(status_code=400, detail="得分不能超过满分")
    for k, v in changes.items():
        setattr(row, k, v)
    row.recorded_by = user.id
    try:
        db.commit()
        db.refresh(row)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="修改后与其他记录冲突") from exc
    return _enrich(row, db, user)


@router.put("/{score_id}/evaluation", response_model=WeeklyTestScoreOut)
def save_evaluation(
    score_id: int,
    body: WeeklyScoreEvaluationSave,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_TEACHER, ROLE_SUBJECT_TEACHER])),
):
    # 同一成绩串行保存，避免重复点击或并发请求创建同一教师的重复评价。
    row = db.query(WeeklyTestScore).filter_by(id=score_id).with_for_update().first()
    if row is None:
        raise HTTPException(status_code=404, detail="成绩记录不存在")
    role = _evaluation_role(db, row, user)
    if role is None:
        raise HTTPException(status_code=403, detail="仅本班班主任和对应学科老师可评价")
    evaluation = db.query(WeeklyScoreEvaluation).filter_by(score_id=row.id, teacher_id=user.id).first()
    if evaluation is None:
        evaluation = WeeklyScoreEvaluation(score_id=row.id, teacher_id=user.id)
        db.add(evaluation)
    evaluation.teacher_name = user.name
    evaluation.teacher_role = role
    evaluation.content = body.content
    db.commit()
    db.refresh(row)
    return _enrich(row, db, user)


@router.delete("/{score_id}")
def delete_score(
    score_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(require_roles([ROLE_ADMIN, ROLE_TEACHER])),
):
    row = db.get(WeeklyTestScore, score_id)
    if row is None:
        raise HTTPException(status_code=404, detail="成绩记录不存在")
    if not _can_manage_class(db, row.class_id, user):
        raise HTTPException(status_code=403, detail="仅管理员和本班班主任可删除月考成绩")
    db.delete(row)
    db.commit()
    return {"ok": True}
