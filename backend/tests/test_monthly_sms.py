"""隔离数据库和模拟 HTTP 传输，禁止发真实短信。"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
import json
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import SecretStr
from requests import Response

from app.core.config import settings
from app.models.class_ import Class, ClassStudent
from app.models.monthly_report import MonthlyReport, MonthlyReportEvaluation
from app.models.monthly_sms import MonthlySmsDelivery
from app.models.student_case import CaseCycle, StudentCase, SubjectPlan
from app.models.user import User
from app.services.monthly_sms import recipients, template_params
from app.tasks import monthly_sms as job


@pytest.fixture(autouse=True)
def sms(monkeypatch):
    monkeypatch.setattr(settings, "monthly_sms_enabled", True)
    monkeypatch.setattr(settings, "monthly_sms_principal_id", 0)
    monkeypatch.setattr(settings, "monthly_sms_access_key_id", SecretStr("test-id"))
    monkeypatch.setattr(settings, "monthly_sms_access_key_secret", SecretStr("test-secret"))
    monkeypatch.setattr(settings, "monthly_sms_sign_name", "测试学校")
    for kind in ("start", "daily", "summary"):
        monkeypatch.setattr(settings, f"monthly_sms_{kind}_template", "SMS_" + kind)
    calls = []

    def send(self, request, **kwargs):
        calls.append(request)
        response = Response()
        response.status_code = 200
        response._content = b'{"Code":"OK","BizId":"simulated"}'
        return response

    monkeypatch.setattr("requests.Session.send", send)
    return calls


def account(db, suffix, role, stage="", name="测试", status="active"):
    user = User(username=f"1390000{suffix:04d}", password_hash="-", role=role,
                supervisor_stage=stage, name=name, status=status)
    db.add(user)
    db.flush()
    return user


def at(day, hour=17):
    return datetime(2027, 1, day, hour, tzinfo=job.SCHOOL_TZ)


def test_schedule_and_entire_month(db, sms):
    junior = account(db, 1, "subject_teacher", "初中")
    senior = account(db, 2, "subject_teacher", "高中")
    moral = account(db, 3, "deyu_director")
    principal = account(db, 4, "admin", name="李娜")
    account(db, 5, "admin")
    account(db, 6, "subject_teacher")
    account(db, 7, "subject_teacher", "高中", status="disabled")
    account(db, 8, "teacher", "初中")
    account(db, 9, "deyu_director").username = "legacy"
    account(db, 10, "deyu_director", status="disabled")
    db.commit()
    start = at(3).date()
    assert job.due_kind(at(1, 9), start) is None
    assert job.due_kind(at(3, 8), start) is None
    assert job.due_kind(at(3, 9).astimezone(timezone.utc), start) == "start"
    assert job.due_kind(at(3, 10), start) is None
    assert job.due_kind(at(10, 16), start) is None
    assert job.due_kind(at(10, 18), start) is None
    job.dispatch(at(3, 9))
    for day in range(1, 32):
        job.dispatch(at(day))
    rows = db.query(MonthlySmsDelivery).all()
    assert len(sms) == len(rows) == 25
    assert all(row.status == "accepted" and row.biz_id == "simulated" for row in rows)
    for user in (junior, senior, moral):
        assert sorted(row.send_date.day for row in rows if row.user_id == user.id) == [3, 3, 4, 5, 6, 7, 8, 9]
    assert [(r.user_id, r.send_date.day) for r in rows if r.kind == "summary"] == [(principal.id, 10)]
    req = sms[-1]
    assert req.method == "POST" and req.url.startswith("https://dysmsapi.aliyuncs.com/")
    query = parse_qs(urlsplit(req.url).query)
    assert query["PhoneNumbers"] == [principal.username]
    assert query["SignName"] == ["测试学校"]
    assert query["TemplateCode"] == ["SMS_summary"]
    assert query["OutId"][0].startswith("monthly-")
    assert json.loads(query["TemplateParam"][0]) == {"period": "2026年12月", "subject": "0/0", "moral": "0/0"}


def test_scope_and_previous_month(db):
    head = account(db, 1, "teacher")
    subject = account(db, 2, "subject_teacher")
    start, end = date(2026, 12, 1), date(2026, 12, 31)
    cycle = CaseCycle(name="测试", grade="测试", school_year="2026", starts_on=start, ends_on=end)
    db.add(cycle)
    for i, stage in enumerate(("初中", "高中")):
        student = account(db, 3 + i, "student")
        cls = Class(name=stage, grade=stage, education_stage=stage, teacher_id=head.id)
        db.add(cls)
        db.flush()
        db.add(ClassStudent(class_id=cls.id, student_id=student.id))
        case = StudentCase(cycle_id=cycle.id, student_id=student.id, class_id=cls.id, owner_teacher_id=head.id)
        db.add(case)
        db.flush()
        db.add(SubjectPlan(student_case_id=case.id, subject="数学", teacher_id=subject.id))
        if i:
            # 班主任占位的未关联科目仍计入应填数。
            db.add(SubjectPlan(student_case_id=case.id, subject="英语", teacher_id=head.id))
        report = MonthlyReport(student_id=student.id, class_id=cls.id, student_case_id=case.id,
                               month_label="2026-12", period_start=start, period_end=end,
                               final_content="已填" if i else "  ")
        report.evaluations.append(MonthlyReportEvaluation(
            teacher_id=subject.id, teacher_role="subject_teacher", teacher_name="不应出现在短信中",
            subject="数学", content=" " if i else "已填"))
        db.add(report)
    db.commit()
    daily = template_params(db, at(3).date(), "daily")
    assert {k: v["progress"] for k, v in daily.items()} == {"初中学科": "1/1", "高中学科": "0/2", "德育": "1/2"}
    assert template_params(db, at(8).date(), "summary") == {
        "全校": {"period": "2026年12月", "subject": "1/3", "moral": "1/2"}}
    report.evaluations[0].content = "补填"
    db.commit()
    assert template_params(db, at(3).date(), "daily")["高中学科"]["progress"] == "1/2"
    assert template_params(db, date(2027, 2, 1), "daily")["高中学科"]["progress"] == "0/2"


def test_ambiguous_principal_fails_closed(db, monkeypatch):
    first = account(db, 1, "admin", name="李娜")
    account(db, 2, "admin", name="李娜")
    db.commit()
    assert not recipients(db, "summary")
    monkeypatch.setattr(settings, "monthly_sms_principal_id", first.id)
    assert [r.user_id for r in recipients(db, "summary")] == [first.id]
    first.name = "其他校长"
    db.commit()
    assert not recipients(db, "summary")


def test_preview_disabled_and_missing_config_never_send(db, sms, monkeypatch, capsys):
    user = account(db, 1, "deyu_director")
    db.commit()
    job.preview(at(3).date())
    assert user.username not in capsys.readouterr().out
    monkeypatch.setattr(settings, "monthly_sms_enabled", False)
    job.dispatch(at(3))
    monkeypatch.setattr(settings, "monthly_sms_enabled", True)
    monkeypatch.setattr(settings, "monthly_sms_daily_template", "")
    job.dispatch(at(3))
    assert not sms and not db.query(MonthlySmsDelivery).count()


def test_workers_restarts_and_unconfirmed_delivery(db, monkeypatch, caplog):
    account(db, 1, "deyu_director")
    account(db, 2, "subject_teacher", "高中")
    db.commit()
    calls = []

    def send(phone, *args):
        calls.append(phone)
        if phone.endswith("1"):
            raise TimeoutError(phone)
        return "isv.INVALID_PARAMETERS", None

    monkeypatch.setattr(job, "send_aliyun", send)
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(job.dispatch, [at(3), at(3)]))
    job.dispatch(at(3))
    assert len(calls) == 2 and all(phone not in caplog.text for phone in calls)
    assert {row.status for row in db.query(MonthlySmsDelivery)} == {"unknown", "rejected"}


def test_permission_rechecked_after_calculation(db, monkeypatch, sms):
    user = account(db, 1, "subject_teacher", "初中")
    db.commit()

    def change_scope(session, day, kind):
        params = template_params(session, day, kind)
        user.supervisor_stage = "高中"
        db.commit()
        return params

    monkeypatch.setattr(job, "template_params", change_scope)
    job.dispatch(at(4))
    assert not sms and not db.query(MonthlySmsDelivery).count()


def test_lifespan_starts_scheduler_and_sends_once(db, monkeypatch, sms):
    import asyncio
    from app.main import app

    account(db, 1, "deyu_director")
    db.commit()

    class Clock:
        @staticmethod
        def now(tz):
            return at(3, 9)

    monkeypatch.setattr(job, "datetime", Clock)

    async def run():
        async with app.router.lifespan_context(app):
            async with asyncio.timeout(5):
                while not sms:
                    await asyncio.sleep(0.01)

    asyncio.run(run())
    assert len(sms) == 1
    assert parse_qs(urlsplit(sms[0].url).query)["TemplateCode"] == ["SMS_start"]


def test_admin_schedule_and_cross_year_dispatch(db, client, sms):
    from app.core.security import create_access_token

    def headers(user):
        return {"Authorization": "Bearer " + create_access_token(user.id, user.role)}

    admin = headers(account(db, 1, "admin", name="李娜"))
    director = headers(account(db, 2, "deyu_director"))
    db.commit()
    url = "/api/admin/monthly-sms/2090-12"
    body = {"start_date": "2090-12-30"}
    assert client.get(url, headers=director).status_code == 403
    assert client.put(url, headers=director, json=body).status_code == 403
    assert client.get(url, headers=admin).json()["start_date"] == "2090-12-03"
    assert client.put(url, headers=admin, json={"start_date": "2091-01-01"}).status_code == 400
    saved = client.put(url, headers=admin, json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["end_date"] == "2091-01-05"
    assert saved.json()["summary_date"] == "2091-01-06"
    assert client.get(url, headers=admin).json() == saved.json()
    assert not sms
    job.dispatch(datetime(2090, 12, 3, 9, tzinfo=job.SCHOOL_TZ))
    assert not sms
    job.dispatch(datetime(2090, 12, 30, 9, tzinfo=job.SCHOOL_TZ))
    assert client.put(url, headers=admin, json=body).status_code == 409
    for day in (3, 6):
        job.dispatch(datetime(2091, 1, day, 17, tzinfo=job.SCHOOL_TZ))
    periods = [json.loads(parse_qs(urlsplit(r.url).query)["TemplateParam"][0])["period"] for r in sms]
    assert periods == ["2090年11月", "2090年11月", "2090年12月", "2090年11月", "2090年12月"]
