"""月评短信收件范围和模板数据。只向短信通道提供汇总数字。"""
import json
import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.class_ import Class
from app.models.monthly_report import MONTHLY_EVAL_ROLE_HEAD, MONTHLY_EVAL_ROLE_SUBJECT
from app.models.user import ROLE_ADMIN, ROLE_DEYU_DIRECTOR, ROLE_SUBJECT_TEACHER, USER_STATUS_ACTIVE, User
from app.services.monthly_writing import writing_rows
from app.services.supervision_scope import supervisor_stage

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Recipient:
    user_id: int
    scope: str
    phone: str = field(repr=False)


def recipients(db: Session, kind: str) -> list[Recipient]:
    active = db.query(User).filter_by(status=USER_STATUS_ACTIVE).populate_existing()
    if kind == "summary":
        principal = active.filter_by(role=ROLE_ADMIN, name="李娜")
        if settings.monthly_sms_principal_id:
            principal = principal.filter_by(id=settings.monthly_sms_principal_id)
        users = principal.limit(2).all()
        if len(users) != 1:
            logger.error("monthly_sms principal_missing_or_ambiguous")
            return []
        targets = [(users[0], "全校")]
    else:
        targets = []
        for user in active.filter(User.role.in_([ROLE_DEYU_DIRECTOR, ROLE_SUBJECT_TEACHER])).order_by(User.id):
            if user.role == ROLE_DEYU_DIRECTOR:
                targets.append((user, "德育"))
            elif stage := supervisor_stage(user):
                targets.append((user, stage + "学科"))

    result = []
    for user, scope in targets:
        if not re.fullmatch(r"1[3-9][0-9]{9}", user.username):
            logger.warning("monthly_sms invalid_mobile user_id=%s scope=%s", user.id, scope)
            continue
        result.append(Recipient(user.id, scope, user.username))
    return result


def template_params(db: Session, day: date, kind: str) -> dict[str, dict[str, str]]:
    last = day.replace(day=1) - timedelta(days=1)
    period = f"{last.year}年{last.month}月"
    scopes = ("初中学科", "高中学科", "德育")
    if kind == "start":
        return {scope: dict(period=period, scope=scope) for scope in scopes}

    stages = dict(db.query(Class.id, Class.education_stage).all())
    rows, _ = writing_rows(db, last.strftime("%Y-%m"), set(stages), viewer=None)
    total, written = Counter(), Counter()
    for row in rows:
        if row["teacher_role"] == MONTHLY_EVAL_ROLE_HEAD:
            keys = ("德育",)
        elif row["teacher_role"] == MONTHLY_EVAL_ROLE_SUBJECT:
            # 校长汇总涵盖全校，未设置正式学段的班级不可归给任一学段主管。
            stage = stages.get(row["class_id"])
            keys = ("学科", stage + "学科") if stage else ("学科",)
        else:
            continue
        total.update(keys)
        if row["writing_status"] == "written":
            written.update(keys)

    def progress(scope):
        return f"{written[scope]}/{total[scope]}"

    if kind == "summary":
        return {"全校": dict(period=period, subject=progress("学科"), moral=progress("德育"))}
    return {scope: dict(period=period, scope=scope, progress=progress(scope)) for scope in scopes}


def send_aliyun(phone: str, template: str, params: dict, delivery_id: int):
    from alibabacloud_dysmsapi20170525.client import Client
    from alibabacloud_dysmsapi20170525.models import SendSmsRequest
    from alibabacloud_tea_openapi.utils_models import Config
    from darabonba.policy.retry import RetryOptions

    client = Client(Config(
        access_key_id=settings.monthly_sms_access_key_id.get_secret_value(),
        access_key_secret=settings.monthly_sms_access_key_secret.get_secret_value(),
        endpoint="dysmsapi.aliyuncs.com",
        connect_timeout=3000, read_timeout=8000,
        retry_options=RetryOptions({"retryable": False}),
    ))
    response = client.send_sms(SendSmsRequest(
        phone_numbers=phone, sign_name=settings.monthly_sms_sign_name, template_code=template,
        template_param=json.dumps(params, ensure_ascii=False), out_id=f"monthly-{delivery_id}",
    ))
    return response.body.code, response.body.biz_id
