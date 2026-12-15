from datetime import date, datetime, timedelta

from sqlalchemy import func, select

from app.models.monthly_sms import MonthlySmsDelivery, MonthlySmsSchedule
from app.services.class_transfer_service import SCHOOL_TZ


def start_for(db, month: date) -> date:
    return db.scalar(select(MonthlySmsSchedule.start_date).filter_by(month=month)) or month.replace(day=3)


def lock_month(db, month: date):
    # 默认排期没有数据库行，按月份加事务锁，让首次发送占位和后台改期串行。
    db.execute(select(func.pg_advisory_xact_lock(73104, month.toordinal())))


def schedule_info(db, month: date):
    start = start_for(db, month)
    now = datetime.now(SCHOOL_TZ)
    earliest = now.date() + timedelta(days=int(now.hour >= 9))
    sent = db.query(MonthlySmsDelivery.id).filter_by(month=month).first() is not None
    return dict(
        month=month.strftime("%Y-%m"), report_month=(month - timedelta(days=1)).strftime("%Y-%m"),
        start_date=start, end_date=start + timedelta(days=6), summary_date=start + timedelta(days=7),
        earliest=earliest, locked=sent or earliest.replace(day=1) > month,
    )
