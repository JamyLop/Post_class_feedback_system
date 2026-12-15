"""月度评定的填报责任与完成状态，供管理端和短信使用。"""
from collections import defaultdict

from sqlalchemy.orm import Session

from app.models.class_ import Class, ClassStudent, ClassTeacher
from app.models.class_transfer import ClassTransferItem
from app.models.monthly_report import MONTHLY_EVAL_ROLE_HEAD, MONTHLY_EVAL_ROLE_SUBJECT, MonthlyReport
from app.models.student_case import StudentCase, SubjectPlan
from app.models.user import ROLE_STUDENT, ROLE_SUBJECT_TEACHER, ROLE_TEACHER, User
from app.services.class_transfer_service import frozen_report_context, same_roster_scope


def transferred_reports(db, student_id, class_id, month_label):
    """Find preserved reports from this student's previous classes in the same roster scope."""
    current = db.get(Class, class_id)
    if current is None:
        return []
    source_ids = {row.source_class_id for row in db.query(ClassTransferItem).filter_by(student_id=student_id)}
    if not source_ids:
        return []
    reports = db.query(MonthlyReport).filter(
        MonthlyReport.student_id == student_id, MonthlyReport.class_id.in_(source_ids),
        MonthlyReport.class_id != class_id, MonthlyReport.month_label == month_label,
    ).order_by(MonthlyReport.id.desc()).all()
    return [report for report in reports if (source := db.get(Class, report.class_id))
            and same_roster_scope(current, source) and frozen_report_context(db, report)]


def historic_content(reports, role, subject):
    for report in reports:
        if role == MONTHLY_EVAL_ROLE_HEAD and report.final_content and report.final_content.strip():
            return report
        if role == MONTHLY_EVAL_ROLE_SUBJECT and any(
            e.teacher_role == role and subject in e.subject.split("、") and e.content and e.content.strip()
            for e in report.evaluations
        ):
            return report
    return None


def resolve_evaluation_role(cls, relations, case, plans, head_subjects, user):
    """查询和保存共用同一任课判定，批量查询时复用已加载的关系。"""
    is_head = (cls is not None and cls.teacher_id == user.id) or any(r.role == "head_teacher" for r in relations)
    initial_subjects = {p.subject.strip() for p in plans}
    if case and cls and case.owner_teacher_id == cls.teacher_id:
        # 旧档案以班主任占位任课 ID；没有明确兼教学科时，不能覆盖班级任课安排。
        # 其他老师的学生专属安排仍优先，班主任明确兼教的学科也保留。
        plans = [p for p in plans if p.teacher_id != cls.teacher_id or p.subject in head_subjects]
    assigned = {p.subject for p in plans if p.teacher_id == user.id}
    configured = {p.subject for p in plans}
    assigned.update(r.subject for r in relations if r.role == "subject_teacher" and r.subject and r.subject not in configured)
    # 德育统一由班主任正文承载，历史任课关系中的德育不能再生成学科评定。
    assigned = {subject for subject in assigned if subject.strip() != "德育"}
    # 班级关系只解析初评科目的负责人，不能给该生增加未建立初评的科目。
    assigned &= initial_subjects
    if assigned:
        return (MONTHLY_EVAL_ROLE_SUBJECT, "、".join(sorted(assigned)))
    if is_head:
        return (MONTHLY_EVAL_ROLE_HEAD, "")
    return None


def writing_rows(
    db: Session, month_label: str, allowed: set[int], *, viewer: User | None,
    student_id: int | None = None, keyword: str = "",
):
    """调用方先限定班级范围。viewer 为空表示读取范围内全部职责，不授予编辑权。"""
    classes = {c.id: c for c in db.query(Class).filter(Class.id.in_(allowed)).all()}
    relations = defaultdict(list)
    for relation in db.query(ClassTeacher).filter(ClassTeacher.class_id.in_(allowed)).all():
        relations[relation.class_id].append(relation)
    # 待办和权限跟随当前名单；历史班级归属保留在转班记录和原月评中。
    q = db.query(ClassStudent, User).join(User, User.id == ClassStudent.student_id).filter(
        ClassStudent.class_id.in_(allowed), User.role == ROLE_STUDENT)
    if student_id is not None:
        q = q.filter(ClassStudent.student_id == student_id)
    members = q.order_by(ClassStudent.class_id, ClassStudent.student_id).all()
    student_ids = {student.id for _, student in members}
    cases = db.query(StudentCase).filter(StudentCase.student_id.in_(student_ids)).order_by(StudentCase.id.desc()).all()
    cases_by_id = {case.id: case for case in cases}
    latest_cases = {}
    for case in cases:
        if case.status != "archived":
            latest_cases.setdefault((case.class_id, case.student_id), case)
    plans = defaultdict(list)
    for plan in db.query(SubjectPlan).filter(SubjectPlan.student_case_id.in_(cases_by_id)).all():
        plans[plan.student_case_id].append(plan)
    teacher_ids = {r.teacher_id for group in relations.values() for r in group}
    teacher_ids.update(p.teacher_id for group in plans.values() for p in group)
    teacher_ids.update(c.teacher_id for c in classes.values())
    if viewer is not None:
        teacher_ids.add(viewer.id)
    teachers = {t.id: t for t in db.query(User).filter(
        User.id.in_(teacher_ids), User.role.in_([ROLE_TEACHER, ROLE_SUBJECT_TEACHER]),
    ).all()}
    reports = {(r.class_id, r.student_id): r for r in db.query(MonthlyReport).filter(
        MonthlyReport.class_id.in_(allowed), MonthlyReport.student_id.in_(student_ids),
        MonthlyReport.month_label == month_label,
    ).all()}
    transferred_ids = {row.student_id for row in db.query(ClassTransferItem.student_id).filter(
        ClassTransferItem.student_id.in_(student_ids)).distinct()}
    rows = []
    student_scopes = {}
    viewer_id = viewer.id if viewer else None
    for member, student in members:
        cls = classes[member.class_id]
        if keyword.strip().casefold() not in f"{student.name} {cls.name}".casefold():
            continue
        own_relations = [r for r in relations[cls.id] if r.teacher_id == viewer_id]
        # 主管的管理职责仅在 supervision 查询生效，日常任课查询仍按本人职责汇总。
        is_head = viewer is None or cls.teacher_id == viewer_id or any(r.role == "head_teacher" for r in own_relations)
        report = reports.get((cls.id, student.id))
        case = cases_by_id.get(report.student_case_id) if report and report.student_case_id else latest_cases.get((cls.id, student.id))
        case_plans = plans[case.id] if case else []
        duty_cls, duty_relations = cls, relations[cls.id]
        history = transferred_reports(db, student.id, cls.id, month_label) if student.id in transferred_ids else []
        head_subjects = {r.subject for r in duty_relations if r.teacher_id == duty_cls.teacher_id and r.role == "subject_teacher"}
        initial_subjects = {p.subject.strip() for p in case_plans if p.subject.strip()}
        if is_head:
            student_scopes[(cls.id, student.id)] = dict(student_id=student.id, student_name=student.name,
                class_id=cls.id, class_name=cls.name, month_label=month_label,
                initial_required=not initial_subjects, total=0, written=0, unwritten=0)
        # 班主任可查看全班任课进度；任课老师仍仅查看本人职责，查看不授予代填权限。
        candidates = teachers.values() if is_head else [viewer]
        # 学科对应个人初评；德育是班主任固定职责，不依赖初评是否单独录入。
        head = teachers.get(duty_cls.teacher_id) if viewer is None else viewer
        duties = [(MONTHLY_EVAL_ROLE_HEAD, "德育", head)] if is_head and head else []
        for teacher in candidates:
            teacher_relations = [r for r in duty_relations if r.teacher_id == teacher.id]
            assignment = resolve_evaluation_role(duty_cls, teacher_relations, case, case_plans, head_subjects, teacher)
            if assignment and assignment[0] == MONTHLY_EVAL_ROLE_SUBJECT:
                # 每个初评科目单独一行；同一老师兼教也不合并成一个计数项。
                for subject in assignment[1].split("、"):
                    if subject in initial_subjects:
                        duties.append((assignment[0], subject, teacher))
        if is_head:
            by_subject = defaultdict(list)
            for duty in duties:
                by_subject[duty[1]].append(duty)
            # 一个初评科目只计一次；多人任课无法唯一确定时走下方待确认行。
            duties = [group[0] for group in by_subject.values() if len(group) == 1]
        for role, subject, teacher in duties:
            content = report.final_content if report and role == MONTHLY_EVAL_ROLE_HEAD else ""
            if report and role == MONTHLY_EVAL_ROLE_SUBJECT:
                content = next((e.content for e in report.evaluations if e.teacher_id == teacher.id and e.teacher_role == role
                                and subject in e.subject.split("、")), "")
                if not content and (report.input_snapshot or {}).get("transfer_origin"):
                    content = next((e.content for e in report.evaluations if e.teacher_role == role and subject in e.subject.split("、")), "")
            historical_report = historic_content(history, role, subject)
            if historical_report:
                content = "历史评定已填写"
            rows.append(dict(student_id=student.id, student_name=student.name, class_id=cls.id,
                             class_name=cls.name, month_label=month_label, teacher_role=role,
                             subject=subject, report_id=historical_report.id if historical_report else report.id if report else None,
                             teacher_id=teacher.id, teacher_name=teacher.name, can_edit=viewer is not None and not historical_report and teacher.id == viewer_id,
                             writing_status="written" if content and content.strip() else "unwritten"))
        if is_head:
            # 初评科目即使尚未关联任课账号也必须可见；不能把未关联误报为全部已填。
            shown_subjects = {s.strip() for _, subject, _ in duties for s in subject.split("、")}
            for plan in case_plans:
                if not plan.subject.strip() or plan.subject.strip() in shown_subjects or plan.subject.strip() == "德育":
                    continue
                rows.append(dict(student_id=student.id, student_name=student.name, class_id=cls.id,
                                 class_name=cls.name, month_label=month_label, teacher_role=MONTHLY_EVAL_ROLE_SUBJECT,
                                 subject=plan.subject, report_id=report.id if report else None,
                                 teacher_id=None, teacher_name=plan.teacher_name.strip() or "待确认任课老师",
                                 can_edit=False, assignment_required=True, writing_status="unwritten"))
                shown_subjects.add(plan.subject.strip())
    return rows, student_scopes
