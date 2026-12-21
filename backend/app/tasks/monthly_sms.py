"""北京时间月评提醒。作为模块单独运行时仅预览，不调用短信接口。"""
import argparse
import asyncio
import json
import logging
import re
from datetime import date, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.monthly_sms import MonthlySmsDelivery as Delivery
from app.services.class_transfer_service import SCHOOL_TZ
from app.services.monthly_sms_schedule import SCOPES, lock_month, start_for, starts_for, summary_date
from app.services.monthly_sms import Recipient, recipients, send_aliyun, template_params

logger = logging.getLogger(__name__)

START_HOUR = 9
SUMMARY_HOUR = 10
DAILY_HOUR = 17
SEND_HOURS = (START_HOUR, SUMMARY_HOUR, DAILY_HOUR)


def due_notices(now, reminder, starts):
    """启动提醒每组一次，日报和校长通报按批次分别计时。"""
    local = now.astimezone(SCHOOL_TZ)
    day = local.date()
    if local.hour == START_HOUR and day == reminder:
        return "start", [(scope, 0) for scope in SCOPES if not any(b.scope == scope for b in starts)]
    if local.hour == SUMMARY_HOUR:
        return "summary", [(b.scope, b.batch_no) for b in starts if day == summary_date(b.first_daily)]
    if local.hour == DAILY_HOUR:
        return "daily", [(b.scope, b.batch_no) for b in starts if 0 <= (day - b.first_daily).days < 7]
    return None, []


def templates():
    return {
        "start": settings.monthly_sms_start_template,
        "daily": settings.monthly_sms_daily_template,
        # 原全校汇总模板只有学科、德育两个合计字段。分组通报复用带组名的进度模板。
        "summary": settings.monthly_sms_daily_template,
    }


def configured() -> bool:
    return all(value.strip() for value in (
        settings.monthly_sms_access_key_id.get_secret_value(),
        settings.monthly_sms_access_key_secret.get_secret_value(),
        settings.monthly_sms_sign_name, *templates().values(),
    ))


def _deliver(db, month: date, start: date, day: date, kind: str, target: Recipient, params: dict, batch_no: int):
    # 先持久化占位再请求供应商。多个 API 进程竞争时只有一个能拿到流水号。
    # 进程中断时保留 unknown，不能假设未送达而重发。
    lock_month(db, month)
    if kind == "start" and (start_for(db, month) != start or any(b.scope == target.scope for b in starts_for(db, month))):
        db.rollback()
        return
    claim = insert(Delivery).values(
        month=month, send_date=day, kind=kind, user_id=target.user_id, scope=target.scope,
        batch_no=batch_no, status="unknown",
    ).on_conflict_do_nothing(constraint="uq_monthly_sms_recipient").returning(Delivery.id)
    delivery_id = db.scalar(claim)
    db.commit()
    if delivery_id is None:
        return

    try:
        code, biz_id = send_aliyun(target.phone, templates()[kind], params, delivery_id)
        status = "accepted" if code == "OK" else "rejected"
        if not code:
            status = "unknown"
    except Exception as exc:
        # SDK 异常文本可能包含完整请求，日志和流水仅记录类型。
        status, code, biz_id = "unknown", type(exc).__name__, None

    safe_code = code if re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", code or "") else None
    db.execute(update(Delivery).where(Delivery.id == delivery_id).values(
        status=status, code=safe_code, biz_id=biz_id,
    ))
    db.commit()
    logger.log(logging.INFO if status == "accepted" else logging.ERROR,
               "monthly_sms id=%s kind=%s status=%s code=%s", delivery_id, kind, status, safe_code)


def dispatch(now: datetime):
    local = now.astimezone(SCHOOL_TZ)
    if local.hour not in SEND_HOURS or not settings.monthly_sms_enabled or not configured():
        return
    day = local.date()
    current = day.replace(day=1)
    # 月末启动时，次月仍要继续统计原评定月份，且不能与新一期相互去重。
    months = [current]
    if day.day <= 8:
        months.insert(0, (current - timedelta(days=1)).replace(day=1))
    for month in months:
        with SessionLocal() as db:
            start = start_for(db, month)
            starts = starts_for(db, month)
            kind, notices = due_notices(now, start, starts)
            if not notices:
                continue
            targets = recipients(db, kind)
            selected = [b for b in starts if (b.scope, b.batch_no) in notices]
            params = template_params(db, month, kind, selected)
            db.commit()
            for scope, number in notices:
                matches = [target for target in targets if target.scope == scope]
                if not matches:
                    logger.warning("monthly_sms no_recipient kind=%s scope=%s", kind, scope)
                for target in matches:
                    if target not in recipients(db, kind):
                        logger.warning("monthly_sms recipient_changed user_id=%s", target.user_id)
                        continue
                    values = params[scope] if kind == "start" else params[scope, number]
                    _deliver(db, month, start, day, kind, target, values, number)


async def run_scheduler():
    if not configured():
        logger.error("monthly_sms disabled_missing_config")
        return
    completed = None
    while True:
        now = datetime.now(SCHOOL_TZ)
        slot = (now.date(), now.hour)
        if now.hour in SEND_HOURS and completed != slot:
            try:
                await asyncio.to_thread(dispatch, now)
                completed = slot
            except Exception as exc:
                logger.error("monthly_sms dispatch_failed error=%s", type(exc).__name__)
        await asyncio.sleep(60 - datetime.now(SCHOOL_TZ).second)


def preview(day: date):
    with SessionLocal() as db:
        print(f"enabled={settings.monthly_sms_enabled} configured={configured()}")
        batches = starts_for(db, day.replace(day=1))
        for kind in templates():
            params = template_params(db, day, kind, batches)
            if kind != "start":
                params = {v["scope"]: v for v in params.values()}
            ids = {scope: [] for scope in SCOPES}
            for target in recipients(db, kind):
                ids[target.scope].append(target.user_id)
            print(json.dumps(dict(kind=kind, user_ids=ids, params=params), ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="只读预览指定发送月份的三种月评短信")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(SCHOOL_TZ).date())
    preview(parser.parse_args().date)
