"""一生一案导出只向排版层提供当前查看人可见的月评正文。"""

from dataclasses import dataclass

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.class_ import Class
from app.models.class_transfer import ClassTransferItem
from app.models.monthly_report import (
    MONTHLY_EVAL_ROLE_HEAD, MONTHLY_EVAL_ROLE_SUBJECT, MONTHLY_STATUS_GENERATED,
    MONTHLY_STATUS_PUBLISHED, MonthlyReport,
)
from app.models.student_case import CaseCycle, StudentCase
from app.models.user import ROLE_ADMIN, ROLE_PARENT, ROLE_STUDENT, ROLE_SUBJECT_TEACHER, ROLE_TEACHER, User
from app.services.class_transfer_service import can_read_transferred_history, frozen_report_context, same_roster_scope
from app.services.student_case_service import is_head_teacher


@dataclass(frozen=True)
class MonthlyComment:
    month: str
    subject: str
    teacher: str
    content: str
    published: bool


def case_monthly_comments(db: Session, case: StudentCase, cycle: CaseCycle | None, user: User) -> list[MonthlyComment] | None:
    """调用方已校验档案访问权。无月评权限返回 None，无可见正文返回空列表。"""
    if not case.class_id or user.role not in (ROLE_ADMIN, ROLE_TEACHER, ROLE_SUBJECT_TEACHER, ROLE_PARENT, ROLE_STUDENT):
        return None
    family = user.role in (ROLE_PARENT, ROLE_STUDENT)
    head = user.role == ROLE_TEACHER and is_head_teacher(db, case.class_id, user.id)
    all_subjects = family or user.role == ROLE_ADMIN or head or can_read_transferred_history(
        db, user, case.student_id, case.class_id
    )

    # 月评可先于建档创建，未绑定案号时按学生、班级和自然月关联，不能按填写时间猜月份。
    classes = {case.class_id}
    if family or user.role == ROLE_ADMIN or head:
        current = db.get(Class, case.class_id)
        for source in db.query(Class).join(ClassTransferItem, ClassTransferItem.source_class_id == Class.id).filter(
            ClassTransferItem.student_id == case.student_id
        ):
            if current and same_roster_scope(current, source):
                classes.add(source.id)
    query = db.query(MonthlyReport).filter(
        MonthlyReport.student_id == case.student_id, MonthlyReport.class_id.in_(classes),
        MonthlyReport.status.in_([MONTHLY_STATUS_PUBLISHED] if family else [MONTHLY_STATUS_PUBLISHED, MONTHLY_STATUS_GENERATED]),
    )
    if cycle:
        query = query.filter(
            or_(MonthlyReport.student_case_id == case.id, MonthlyReport.student_case_id.is_(None)),
            MonthlyReport.month_label.between(cycle.starts_on.strftime("%Y-%m"), cycle.ends_on.strftime("%Y-%m")),
        )
    else:
        query = query.filter(MonthlyReport.student_case_id == case.id)

    comments = []
    seen = set()
    for report in query.order_by(MonthlyReport.month_label.desc(), MonthlyReport.status.desc(), MonthlyReport.id.desc()):
        if report.class_id != case.class_id and not frozen_report_context(db, report):
            continue
        published = report.status == MONTHLY_STATUS_PUBLISHED
        evaluations = [dict(teacher_role=e.teacher_role, teacher_id=e.teacher_id, teacher_name=e.teacher_name,
                            subject=e.subject, content=e.content) for e in report.evaluations]
        if published:
            evaluations.extend((report.input_snapshot or {}).get("transfer_published_evaluations", []))

        # 发布人可能是管理员，不能用 reviewed_by 推断评语作者。班主任正文以定稿为准。
        head_entry = next((e for e in evaluations if e.get("teacher_role") == MONTHLY_EVAL_ROLE_HEAD), {})
        if all_subjects:
            content = (report.final_content or "").strip() or (head_entry.get("content") or "").strip()
            if content and (report.month_label, "德育", content) not in seen:
                teacher = head_entry.get("teacher_name") if content == (head_entry.get("content") or "").strip() else ""
                comments.append(MonthlyComment(report.month_label, "德育", teacher or "", content, published))
                seen.add((report.month_label, "德育", content))
        for entry in evaluations:
            if entry.get("teacher_role") != MONTHLY_EVAL_ROLE_SUBJECT:
                continue
            if not all_subjects and entry.get("teacher_id") != user.id:
                continue
            subject = (entry.get("subject") or "").strip() or "学科"
            content = (entry.get("content") or "").strip()
            key = (report.month_label, subject, entry.get("teacher_id"), content)
            if not content or key in seen:
                continue
            seen.add(key)
            comments.append(MonthlyComment(report.month_label, subject, entry.get("teacher_name") or "", content, published))
    return comments
