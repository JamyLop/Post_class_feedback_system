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
from app.services.monthly_sms_schedule import lock_month, start_for
from app.services.monthly_sms import Recipient, recipients, send_aliyun, template_params

logger = logging.getLogger(__name__)


def due_kind(now: datetime, start: date) -> str | None:
    """允许在触发当小时内恢复，不跨时段补发滞后的进度。"""
    local = now.astimezone(SCHOOL_TZ)
    offset = (local.date() - start).days
    if offset == 0 and local.hour == 9:
        return "start"
    if local.hour == 17 and 0 <= offset <= 7:
        return "summary" if offset == 7 else "daily"
    return None


def templates():
    return {
        "start": settings.monthly_sms_start_template,
        "daily": settings.monthly_sms_daily_template,
        "summary": settings.monthly_sms_summary_template,
    }


def configured() -> bool:
    return all(value.strip() for value in (
        settings.monthly_sms_access_key_id.get_secret_value(),
        settings.monthly_sms_access_key_secret.get_secret_value(),
        settings.monthly_sms_sign_name, *templates().values(),
    ))


def _deliver(db, month: date, start: date, day: date, kind: str, target: Recipient, params: dict):
    # 先持久化占位再请求供应商。多个 API 进程竞争时只有一个能拿到流水号。
    # 进程中断时保留 unknown，不能假设未送达而重发。
    lock_month(db, month)
    if start_for(db, month) != start:
        db.rollback()
        return
    claim = insert(Delivery).values(
        month=month, send_date=day, kind=kind, user_id=target.user_id, scope=target.scope, status="unknown",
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
    if local.hour not in (9, 17) or not settings.monthly_sms_enabled or not configured():
        return
    day = local.date()
    current = day.replace(day=1)
    # 月末启动时，次月仍要继续统计原评定月份，且不能与新一期相互去重。
    months = [current]
    if day.day <= 7:
        months.insert(0, (current - timedelta(days=1)).replace(day=1))
    for month in months:
        with SessionLocal() as db:
            start = start_for(db, month)
            kind = due_kind(now, start)
            if not kind:
                continue
            targets = recipients(db, kind)
            if not targets:
                logger.warning("monthly_sms no_recipient kind=%s", kind)
                continue
            params = template_params(db, start, kind)
            db.commit()
            for target in targets:
                if target not in recipients(db, kind):
                    logger.warning("monthly_sms recipient_changed user_id=%s", target.user_id)
                    continue
                _deliver(db, month, start, day, kind, target, params[target.scope])


async def run_scheduler():
    if not configured():
        logger.error("monthly_sms disabled_missing_config")
        return
    completed = None
    while True:
        now = datetime.now(SCHOOL_TZ)
        slot = (now.date(), now.hour)
        if now.hour in (9, 17) and completed != slot:
            try:
                await asyncio.to_thread(dispatch, now)
                completed = slot
            except Exception as exc:
                logger.error("monthly_sms dispatch_failed error=%s", type(exc).__name__)
        await asyncio.sleep(60 - datetime.now(SCHOOL_TZ).second)


def preview(day: date):
    with SessionLocal() as db:
        print(f"enabled={settings.monthly_sms_enabled} configured={configured()}")
        for kind in templates():
            params = template_params(db, day, kind)
            ids = {scope: [] for scope in params}
            for target in recipients(db, kind):
                ids[target.scope].append(target.user_id)
            print(json.dumps(dict(kind=kind, user_ids=ids, params=params), ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="只读预览指定发送月份的三种月评短信")
    parser.add_argument("--date", type=date.fromisoformat, default=datetime.now(SCHOOL_TZ).date())
    preview(parser.parse_args().date)
