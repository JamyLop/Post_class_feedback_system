from datetime import date, datetime
from unittest.mock import AsyncMock, patch

from app.models.class_ import StudentGuardian
from app.models.family_access import FamilyAccessLog
from app.models.monthly_report import MonthlyReport
from app.models.weekly_score import WeeklyTestScore
from tests.conftest import _captcha_fields
from tests.test_student_cases import _create_cycle_and_case, _setup_high3, _submit_and_approve


LOGS = "/api/admin/family-access-logs"


def test_beijing_date_filter_includes_both_midnight_boundaries(client, auth, db):
    admin = auth("admin")
    for instant in (
        "2026-11-29T15:59:59.999999+00:00",
        "2026-11-29T16:00:00+00:00",
        "2026-11-30T15:59:59.999999+00:00",
        "2026-11-30T16:00:00+00:00",
    ):
        db.add(FamilyAccessLog(actor_id=1, actor_name="测试家长", actor_role="parent", event="view",
                               content=instant, created_at=datetime.fromisoformat(instant)))
    db.commit()
    day = "2026-11-30"
    params = {"keyword": "测试家长", "event": "view", "start_date": day, "end_date": day}
    page = client.get(LOGS, headers=admin, params={**params, "limit": 1, "offset": 1}).json()
    assert page["total"] == 2
    assert [r["content"] for r in page["items"]] == ["2026-11-29T16:00:00+00:00"]
    for key in ("start_date", "end_date"):
        assert client.get(LOGS, headers=admin, params={key: day}).json()["total"] == 3
    assert client.get(LOGS, headers=admin, params={**params, "event": "login"}).json()["total"] == 0
    assert client.get(LOGS, headers=admin, params={**params, "end_date": "2026-11-29"}).status_code == 422


def test_logins_reads_permissions_and_filters(client, auth, db, seed_users):
    class_id = _setup_high3(db, seed_users)
    _, case_id = _create_cycle_and_case(client, auth, class_id, seed_users)
    admin, teacher, parent, student = (auth(key) for key in ("admin", "teacher1", "parent1", "student1"))
    db.add(StudentGuardian(parent_id=seed_users["parent1"], student_id=seed_users["student1"]))
    db.commit()
    case_url = f"/api/student-cases/{case_id}"
    assert client.get(case_url, headers=parent).status_code == 403
    assert client.get(LOGS).status_code in (401, 403)
    for headers in [teacher, parent, student]:
        assert client.get(LOGS, headers=headers).status_code == 403
    failed = client.post("/api/auth/login", json={
        "username": "parent1", "password": "wrong", **_captcha_fields(client),
    })
    assert failed.status_code == 401
    assert client.get("/api/auth/me", headers=parent).status_code == 200
    assert client.get(LOGS, headers=admin).json()["total"] == 2
    _submit_and_approve(client, auth, case_id)
    assert client.get("/api/student-cases/children", headers=parent).status_code == 200
    for headers in [teacher, student, parent]:
        assert client.get(case_url, headers=headers).status_code == 200
    result = client.get(LOGS, headers=admin, params={"event": "view", "keyword": "张三"}).json()
    assert result["total"] == 3
    latest, previous, directory = result["items"]
    assert latest["actor_id"] == seed_users["parent1"] and latest["student_id"] == seed_users["student1"]
    assert latest["student_name"] == "张三" and str(case_id) in latest["content"]
    assert previous["actor_role"] == "student" and previous["content"] == latest["content"]
    assert directory["student_id"] is None and directory["content"] == "学生档案目录"
    assert client.get(LOGS, headers=admin, params={"limit": 1, "offset": 1}).json()["items"] == [previous]
    assert client.get(LOGS, headers=admin, params={"keyword": "%"}).json()["total"] == 0


def test_only_visible_report_and_score_content_is_logged(client, auth, db, seed_users):
    class_id = _setup_high3(db, seed_users)
    student = seed_users["student1"]
    db.add(StudentGuardian(parent_id=seed_users["parent1"], student_id=student))
    report = MonthlyReport(class_id=class_id, student_id=student, month_label="2026-10",
                           period_start=date(2026, 10, 1), period_end=date(2026, 10, 31), status="published")
    db.add_all([report, WeeklyTestScore(class_id=class_id, student_id=student, subject="数学",
                                        exam_date=date(2026, 10, 20), score=80, max_score=100,
                                        recorded_by=seed_users["teacher1"])])
    db.commit()
    parent, admin = auth("parent1"), auth("admin")
    for endpoint in ["/api/monthly-reports", "/api/monthly-exam-scores"]:
        assert client.get(endpoint, headers=parent, params={"student_id": seed_users["student2"]}).json() == []
        assert len(client.get(endpoint, headers=parent, params={"student_id": student}).json()) == 1
        assert client.get(endpoint, headers=parent, params={"student_id": student, "offset": 1}).json() == []
    assert client.get(f"/api/monthly-reports/{report.id}", headers=parent).status_code == 200
    data = client.get(LOGS, headers=admin, params={"event": "view"}).json()
    assert [r["content"] for r in data["items"]] == [
        f"2026-10 月度评定 #{report.id}", "月考成绩列表", "月度评定列表",
    ]
    assert all(r["student_id"] == student for r in data["items"])


def test_wechat_bind_and_login_are_recorded_once(client, auth):
    admin = auth("admin")
    with patch("app.services.wx_service.jscode2session", new=AsyncMock(return_value=("test-family-openid", None))):
        ticket = client.post("/api/auth/wx-login", json={"code": "test-code"}).json()["bind_ticket"]
        assert client.get(LOGS, headers=admin).json()["total"] == 0
        response = client.post("/api/auth/wx-bind", json={
            "username": "student1", "password": "test123456", "bind_ticket": ticket,
        })
        assert response.status_code == 200, response.text
        assert client.post("/api/auth/wx-login", json={"code": "test-code"}).status_code == 200
    rows = client.get(LOGS, headers=admin, params={"event": "login"}).json()["items"]
    assert [row["content"] for row in rows] == ["微信登录", "微信绑定并登录"]
