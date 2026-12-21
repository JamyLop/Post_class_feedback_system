from datetime import date, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, select

from app.models.class_ import Class
from app.models.monthly_sms import MonthlySmsDelivery, MonthlySmsSchedule, MonthlyWritingStart
from app.models.monthly_report import MONTHLY_EVAL_ROLE_HEAD
from app.models.user import ROLE_DEYU_DIRECTOR, USER_STATUS_ACTIVE
from app.services.class_transfer_service import SCHOOL_TZ
from app.services.supervision_scope import supervisor_stage

SCOPES = ("初中学科", "高中学科", "德育")


def school_now():
    return datetime.now(SCHOOL_TZ)


def supervisor_scope(user):
    if user.role == ROLE_DEYU_DIRECTOR and user.status == USER_STATUS_ACTIVE:
        return "德育"
    stage = supervisor_stage(user)
    return stage + "学科" if stage else None


def writing_scope(role, stage):
    if role == MONTHLY_EVAL_ROLE_HEAD:
        return "德育"
    return stage + "学科" if stage in ("初中", "高中") else None


def report_label(month):
    return (month.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")


def starts_for(db, month):
    return db.query(MonthlyWritingStart).filter_by(month=month).filter(
        MonthlyWritingStart.scope.in_(SCOPES)
    ).order_by(MonthlyWritingStart.scope, MonthlyWritingStart.batch_no).all()


def summary_date(first):
    return first + timedelta(days=7)


def first_daily_date(now):
    # 已过当天的统计时间则从明天起发满七次，填写权限立即开放。
    return now.date() + timedelta(days=int(now.hour >= 17))


def period_info(db, user, now=None):
    month = (now or school_now()).date().replace(day=1)
    opened = {(row.scope, cid) for row in starts_for(db, month) for cid in row.class_ids}
    return dict(report_month=report_label(month), scope=supervisor_scope(user), opened=opened)


def class_query(db, scope):
    query = db.query(Class)
    if scope == "德育":
        return query
    return query.filter(Class.education_stage == scope.removesuffix("学科"))


def describe_batches(rows, names):
    return [dict(scope=r.scope, batch_no=r.batch_no, first_daily=r.first_daily,
                 last_daily=r.first_daily + timedelta(days=6), summary_date=summary_date(r.first_daily),
                 class_names=[names.get(cid, "已移出管理范围") for cid in r.class_ids])
            for r in rows]


def management_info(db, user, now=None):
    scope = supervisor_scope(user)
    if not scope:
        raise HTTPException(403, "仅主管可选择启动班级")
    month = (now or school_now()).date().replace(day=1)
    rows = [r for r in starts_for(db, month) if r.scope == scope]
    classes = class_query(db, scope).order_by(Class.school_year.desc(), Class.grade, Class.name, Class.id).all()
    assigned = {cid: r.batch_no for r in rows for cid in r.class_ids}
    return dict(report_month=report_label(month), scope=scope,
                classes=[dict(id=c.id, name=c.name, grade=c.grade, school_year=c.school_year,
                              batch_no=assigned.get(c.id)) for c in classes],
                batches=describe_batches(rows, {c.id: c.name for c in classes}))


def start_writing(db, user, label, requested_scope, class_ids):
    scope = supervisor_scope(user)
    if not scope or scope != requested_scope:
        raise HTTPException(403, "仅主管可启动本人负责的月度评定")
    now = school_now()
    month = now.date().replace(day=1)
    lock_month(db, month)
    if label != report_label(month):
        raise HTTPException(409, "评定月份已变更，请刷新后重新确认")
    selected = set(class_ids)
    allowed = class_query(db, scope).filter(Class.id.in_(selected)).order_by(Class.id).with_for_update().all()
    if not selected or len(allowed) != len(selected):
        raise HTTPException(403, "所选班级不存在或超出管理范围，请刷新后重新选择")
    # 按月加锁后检查整批，重复请求返回原结果；部分重叠时不拆分、不重置计时。
    rows = [r for r in starts_for(db, month) if r.scope == scope]
    for row in rows:
        if selected == set(row.class_ids):
            return management_info(db, user, now)
        if selected.intersection(row.class_ids):
            raise HTTPException(409, "部分班级已经启动，请刷新后重新选择未启动班级")
    db.add(MonthlyWritingStart(month=month, scope=scope, started_by=user.id, class_ids=sorted(selected),
                               batch_no=max((r.batch_no for r in rows), default=0) + 1,
                               first_daily=first_daily_date(now)))
    db.commit()
    return management_info(db, user, now)


def writing_block(period, label, role, stage, class_id):
    if label != period["report_month"]:
        return f"本月只能填写 {period['report_month']} 的月度评定"
    scope = writing_scope(role, stage)
    if not scope:
        return "班级未设置学段，请联系管理员"
    if (scope, class_id) not in period["opened"]:
        return f"{scope}主管尚未为本班启动本期评定"
    return ""


def start_for(db, month: date) -> date:
    return db.scalar(select(MonthlySmsSchedule.start_date).filter_by(month=month)) or month.replace(day=3)


def lock_month(db, month: date):
    # 默认排期没有数据库行，按月份加事务锁，让首次发送占位和后台改期串行。
    db.execute(select(func.pg_advisory_xact_lock(73104, month.toordinal())))


def schedule_info(db, month: date):
    start = start_for(db, month)
    now = school_now()
    earliest = now.date() + timedelta(days=int(now.hour >= 9))
    starts = starts_for(db, month)
    sent = db.query(MonthlySmsDelivery.id).filter_by(month=month, kind="start").first() is not None
    return dict(
        month=month.strftime("%Y-%m"), report_month=report_label(month),
        start_date=start, batches=describe_batches(starts, dict(db.query(Class.id, Class.name).all())),
        earliest=earliest, locked=sent or earliest.replace(day=1) > month,
    )
