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
from app.models.monthly_sms import MonthlySmsDelivery, MonthlyWritingStart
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


def open_scopes(db, day, *scopes):
    for i, scope in enumerate(scopes, 1):
        from app.services.monthly_sms_schedule import class_query
        db.add(MonthlyWritingStart(month=day.replace(day=1), scope=scope, started_by=i, first_daily=day,
                                   batch_no=1, class_ids=[c.id for c in class_query(db, scope)]))
    db.commit()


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
    job.dispatch(at(3, 8))
    assert not sms
    job.dispatch(at(3, 9).astimezone(timezone.utc))
    open_scopes(db, start, "初中学科", "高中学科", "德育")
    for day in range(1, 32):
        job.dispatch(at(day, 10))
        job.dispatch(at(day, 17))
    job.dispatch(at(10, 10))  # 重启重复检查，同一天同一校长只发每组一条。
    rows = db.query(MonthlySmsDelivery).all()
    assert len(sms) == len(rows) == 27
    assert all(row.status == "accepted" and row.biz_id == "simulated" for row in rows)
    for user in (junior, senior, moral):
        assert sorted(row.send_date.day for row in rows if row.user_id == user.id) == [3, 3, 4, 5, 6, 7, 8, 9]
    assert {(r.user_id, r.send_date.day, r.scope) for r in rows if r.kind == "summary"} == {
        (principal.id, 10, scope) for scope in ("初中学科", "高中学科", "德育")
    }
    for req, scope in zip(sms[-3:], sorted(("初中学科", "高中学科", "德育"))):
        assert req.method == "POST" and req.url.startswith("https://dysmsapi.aliyuncs.com/")
        query = parse_qs(urlsplit(req.url).query)
        assert query["PhoneNumbers"] == [principal.username]
        assert query["SignName"] == ["测试学校"]
        assert query["TemplateCode"] == ["SMS_daily"]
        assert query["OutId"][0].startswith("monthly-")
        assert json.loads(query["TemplateParam"][0]) == {
            "period": "2026年12月", "scope": scope + "第1批", "progress": "0/0"}


def test_principal_only_at_ten_and_supervisor_only_at_seventeen(db, sms):
    principal = account(db, 1, "admin", name="李娜")
    supervisor = account(db, 2, "subject_teacher", "高中")
    open_scopes(db, at(3).date(), "初中学科")
    open_scopes(db, at(5).date(), "高中学科")
    job.dispatch(at(10, 9))
    assert not sms
    job.dispatch(at(10, 10).astimezone(timezone.utc))
    row = db.query(MonthlySmsDelivery).one()
    assert (row.kind, row.scope, row.user_id) == ("summary", "初中学科", principal.id)
    job.dispatch(at(10, 11))
    assert len(sms) == 1
    job.dispatch(at(10, 17))
    daily = db.query(MonthlySmsDelivery).filter_by(kind="daily").one()
    assert (daily.scope, daily.user_id) == ("高中学科", supervisor.id)
    assert len(sms) == 2
    # 即使当天上午没有执行过，下午也不能给校长发通报。
    job.dispatch(at(12, 17))
    assert len(sms) == 2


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
    assert template_params(db, at(8).date(), "summary") == daily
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
    assert {r.user_id for r in recipients(db, "summary")} == {first.id}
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
    open_scopes(db, at(3).date(), "高中学科", "德育")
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

    open_scopes(db, at(3).date(), "初中学科")

    def change_scope(session, day, kind, batches):
        params = template_params(session, day, kind, batches)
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
    assert saved.json()["batches"] == []
    assert client.get(url, headers=admin).json() == saved.json()
    assert not sms
    job.dispatch(datetime(2090, 12, 3, 9, tzinfo=job.SCHOOL_TZ))
    assert not sms
    job.dispatch(datetime(2090, 12, 30, 9, tzinfo=job.SCHOOL_TZ))
    assert client.put(url, headers=admin, json=body).status_code == 409
    open_scopes(db, date(2090, 12, 30), "初中学科", "高中学科", "德育")
    assert {b["summary_date"] for b in client.get(url, headers=admin).json()["batches"]} == {"2091-01-06"}
    for day in (3, 6):
        for hour in (10, 17):
            job.dispatch(datetime(2091, 1, day, hour, tzinfo=job.SCHOOL_TZ))
    periods = [json.loads(parse_qs(urlsplit(r.url).query)["TemplateParam"][0])["period"] for r in sms]
    assert periods == ["2090年11月"] * 5


def headers_for(user):
    from app.core.security import create_access_token
    return {"Authorization": "Bearer " + create_access_token(user.id, user.role)}


def test_independent_starts_late_day_rollover_and_group_summaries(client, db, monkeypatch, sms):
    from app.services import monthly_sms_schedule as schedule

    junior = account(db, 1, "subject_teacher", "初中")
    senior = account(db, 2, "subject_teacher", "高中")
    moral = account(db, 3, "deyu_director")
    principal = account(db, 4, "admin", name="李娜")
    regular = account(db, 5, "subject_teacher")
    head = account(db, 6, "teacher")
    classes = [Class(name=stage, education_stage=stage, grade=stage, teacher_id=head.id) for stage in ("初中", "高中")]
    db.add_all(classes)
    db.commit()
    url = "/api/monthly-reports/writing-period"
    clock = at(2, 16)
    monkeypatch.setattr(schedule, "school_now", lambda: clock)

    def start(user, scope, month="2026-12"):
        return client.post(url + "/start", headers=headers_for(user),
                           json={"report_month": month, "scope": scope,
                                 "class_ids": [classes[int(scope == "高中学科")].id]})

    assert client.get(url, headers=headers_for(junior)).json()["report_month"] == "2026-12"
    assert start(principal, "德育").status_code == 403
    assert start(regular, "高中学科").status_code == 403
    assert start(junior, "高中学科").status_code == 403
    assert start(junior, "初中学科", "2027-01").status_code == 409
    job.dispatch(at(1))
    assert not sms
    assert start(junior, "初中学科").json()["batches"][0]["summary_date"] == "2027-01-09"
    job.dispatch(at(2))
    job.dispatch(at(3, 9))
    assert {r.scope for r in db.query(MonthlySmsDelivery).filter_by(kind="start")} == {"高中学科", "德育"}
    clock = at(4, 17)
    assert start(junior, "初中学科").json()["batches"][0]["first_daily"] == "2027-01-02"
    assert start(senior, "高中学科").json()["batches"][0]["first_daily"] == "2027-01-05"
    for day in range(3, 32):
        job.dispatch(at(day, 10))
        job.dispatch(at(day, 17))
    # 德育尚未启动，其他两组仍各发一次；初中通报当天高中继续发进度。
    assert {(r.scope, r.send_date.day) for r in db.query(MonthlySmsDelivery).filter_by(kind="summary")} == {
        ("初中学科", 9), ("高中学科", 12)}
    assert db.query(MonthlySmsDelivery).filter_by(
        kind="daily", user_id=senior.id, send_date=at(9).date()).count() == 1
    clock = at(31, 18)
    assert start(moral, "德育").json()["batches"][0]["summary_date"] == "2027-02-08"
    assert db.query(MonthlyWritingStart).count() == 3
    for day in range(1, 10):
        for hour in (10, 17):
            job.dispatch(at(day, hour).replace(month=2))
            job.dispatch(at(day, hour).replace(month=2))
    rows = db.query(MonthlySmsDelivery).all()
    for who, first in [(junior, 2), (senior, 5), (moral, 1)]:
        dates = sorted(r.send_date.day for r in rows if r.user_id == who.id and r.kind == "daily")
        assert dates == list(range(first, first + 7))
    assert {(r.scope, r.send_date) for r in rows if r.user_id == principal.id} == {
        ("初中学科", at(9).date()), ("高中学科", at(12).date()), ("德育", date(2027, 2, 8))}
    assert len(sms) == 26
    assert all(json.loads(parse_qs(urlsplit(req.url).query)["TemplateParam"][0])["period"] == "2026年12月"
               for req in sms)


def test_writing_requires_previous_month_and_correct_scope(client, db, monkeypatch):
    from app.services import monthly_sms_schedule as schedule
    from app.models.class_ import ClassTeacher

    head = account(db, 1, "teacher")
    subject = account(db, 2, "subject_teacher")
    student = account(db, 3, "student")
    cls = Class(name="测试班", grade="初三", education_stage="初中", teacher_id=head.id)
    cycle = CaseCycle(name="测试", school_year="2026", starts_on=date(2026, 9, 1), ends_on=date(2027, 6, 30))
    db.add_all([cls, cycle])
    db.flush()
    case = StudentCase(cycle_id=cycle.id, student_id=student.id, class_id=cls.id, owner_teacher_id=head.id)
    db.add(case)
    db.flush()
    db.add_all([ClassStudent(class_id=cls.id, student_id=student.id),
                ClassTeacher(class_id=cls.id, teacher_id=subject.id, role="subject_teacher", subject="数学"),
                SubjectPlan(student_case_id=case.id, subject="数学", teacher_id=subject.id)])
    db.commit()
    clock = at(1).replace(year=2026, month=12)
    monkeypatch.setattr(schedule, "school_now", lambda: clock)
    base = "/api/monthly-reports"
    payload = dict(class_id=cls.id, student_id=student.id, month_label="2026-11", final_content="评定")
    h, s = headers_for(head), headers_for(subject)
    info = client.get(base + "/writing-period", headers=h).json()
    assert info["report_month"] == "2026-11"
    assert info["classes"][str(cls.id)] == {"head": True, "name": cls.name, "subject_scope": "初中学科", "opened": []}
    open_scopes(db, clock.date(), "高中学科")
    for headers in (s, h):
        assert client.post(base, headers=headers, json=payload).status_code == 409
    row, = client.get(base + "/writing-status?month_label=2026-11", headers=s).json()["items"]
    assert not row["can_edit"] and "初中" in row["blocked_reason"]
    open_scopes(db, clock.date(), "初中学科")
    for label in ("2026-12", "2026-10"):
        assert client.post(base, headers=s, json={**payload, "month_label": label}).status_code == 409
    saved = client.post(base, headers=s, json=payload)
    assert saved.status_code == 200, saved.text
    url = base + "/" + str(saved.json()["id"])
    assert client.get(url, headers=h).json()["can_manage"] is False
    assert client.put(url, headers=h, json={"final_content": "德育"}).status_code == 409
    assert client.post(base, headers=h, json=payload).status_code == 409
    open_scopes(db, clock.date(), "德育")
    clock = clock.replace(day=31)
    assert client.put(url, headers=h, json={"final_content": "德育"}).status_code == 200
    assert client.put(url + "/evaluation", headers=s, json={"content": "补录"}).status_code == 200
    clock = at(1, 0)
    assert client.get(url, headers=s).json()["can_evaluate"] is False
    assert client.put(url + "/evaluation", headers=s, json={"content": "错月"}).status_code == 409
    assert client.put(url, headers=h, json={"final_content": "错月"}).status_code == 409
    assert client.delete(url, headers=h).status_code == 409
    assert client.get(url, headers=h).json()["final_content"] == "德育"

def test_select_classes_by_batch_and_isolate_progress(client, db, monkeypatch, sms):
    from app.services import monthly_sms_schedule as schedule

    clock = at(3, 13)
    monkeypatch.setattr(schedule, "school_now", lambda: clock)
    manager = account(db, 1, "subject_teacher", "高中")
    head = account(db, 2, "teacher")
    teacher = account(db, 3, "subject_teacher")
    principal = account(db, 4, "admin", name="李娜")
    moral = account(db, 5, "deyu_director")
    cycle = CaseCycle(name="测试", school_year="2026", starts_on=date(2026, 9, 1), ends_on=date(2027, 7, 1))
    db.add(cycle)
    ids, students = [], []
    for i, grade in enumerate(["高一", "高一", "高一", "高二", "初三"]):
        cls = Class(name=f"测试{i}", grade=grade, education_stage="初中" if i == 4 else "高中", teacher_id=head.id)
        db.add(cls)
        student = account(db, 10 + i, "student")
        ids.append(cls.id)
        students.append(student.id)
        db.add(ClassStudent(class_id=cls.id, student_id=student.id))
        case = StudentCase(cycle_id=cycle.id, student_id=student.id, class_id=cls.id, owner_teacher_id=head.id)
        db.add(case)
        db.flush()
        db.add(SubjectPlan(student_case_id=case.id, subject="数学", teacher_id=teacher.id))
    db.commit()
    base = "/api/monthly-reports"
    url = base + "/writing-period"
    headers = headers_for(manager)
    def start(selection, who=manager, scope="高中学科"):
        return client.post(url + "/start", headers=headers_for(who),
                           json=dict(report_month="2026-12", scope=scope, class_ids=selection))

    def write(i, who=teacher):
        return client.post(base, headers=headers_for(who), json=dict(student_id=students[i], class_id=ids[i],
                           month_label="2026-12", final_content="评定"))

    assert client.get(url + "?manage=true", headers=headers_for(teacher)).status_code == 403
    choices = client.get(url + "?manage=true", headers=headers).json()["classes"]
    assert {c["id"] for c in choices} == set(ids[:4])
    assert start([]).status_code == 422
    assert start([ids[0], ids[4]]).status_code == 403
    assert not db.query(MonthlyWritingStart).count()
    first = start(ids[:2]).json()
    assert first["batches"][0]["class_names"] == ["测试0", "测试1"]
    assert start([ids[1], ids[0]]).json() == first
    assert start(ids[1:3]).status_code == 409
    assert write(2).status_code == 409
    assert write(0, head).status_code == 409
    assert write(0).status_code == 200
    assert start([ids[2]]).json()["batches"][1]["batch_no"] == 2
    assert start([ids[0]], moral, "德育").status_code == 200
    assert write(0, head).status_code == 200
    assert write(1, head).status_code == 409
    assert write(3).status_code == 409
    own = client.get(url, headers=headers_for(teacher)).json()["classes"]
    assert own[str(ids[2])]["opened"] == ["高中学科"]
    assert own[str(ids[3])]["opened"] == []
    job.dispatch(at(3))
    job.dispatch(at(3))
    assert len(sms) == 3
    def counts(requests):
        data = [json.loads(parse_qs(urlsplit(r.url).query)["TemplateParam"][0]) for r in requests]
        return {p["scope"]: p["progress"] for p in data}
    assert counts(sms) == {"高中学科第1批": "1/2", "高中学科第2批": "0/1", "德育第1批": "1/1"}
    clock = at(6, 15)
    assert start([ids[3]]).json()["batches"][2]["summary_date"] == "2027-01-13"
    assert write(2).status_code == 200
    job.dispatch(at(10, 10))
    job.dispatch(at(10, 10))
    assert len(sms) == 6
    assert counts(sms[3:]) == {"高中学科第1批": "1/2", "高中学科第2批": "1/1", "德育第1批": "1/1"}
    assert all(parse_qs(urlsplit(r.url).query)["PhoneNumbers"] == [principal.username] for r in sms[3:])
    job.dispatch(at(13, 10))
    assert counts(sms[6:]) == {"高中学科第3批": "0/1"}
