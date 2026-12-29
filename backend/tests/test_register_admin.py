"""注册（邀请码）与管理员控制台接口测试。"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

from app.models.invite import InviteCode


def _create_invite(db, code, role="student", admin_id=None, expires_at=None, max_uses=1):
    invite = InviteCode(
        code=code, role=role, created_by=admin_id or 0, expires_at=expires_at,
        max_uses=max_uses, used_count=0,
    )
    db.add(invite)
    db.commit()
    return invite.id


def _captcha_fields(client):
    r = client.get("/api/auth/captcha")
    assert r.status_code == 200, r.text
    captcha_id = r.json()["captcha_id"]
    from app.services import captcha_service

    code, _exp = captcha_service._store[captcha_id]
    return {"captcha_id": captcha_id, "captcha_code": code}


def _register(client, username, role="student", code="ABCD1234", password="test123456"):
    return client.post(
        "/api/auth/register",
        json={
            "username": username,
            "password": password,
            "name": "新同学",
            "role": role,
            "invite_code": code,
            **_captcha_fields(client),
        },
    )


def test_dorm_invite_registration_and_building_scope(client, auth, seed_users):
    admin = auth("admin")
    invites = "/api/admin/invite-codes"
    created = client.post(invites, headers=admin, json={"role": "dorm_manager"})
    assert created.status_code == 200, created.text
    code = created.json()["code"]
    assert _register(client, "13800000061", role="admin", code=code).status_code == 400
    assert _register(client, "invalid", role="dorm_manager", code=code).status_code == 400
    result = _register(client, "13800000061", role="dorm_manager", code=code)
    assert result.status_code == 200, result.text
    assert result.json()["role"] == "dorm_manager"
    assert _register(client, "13800000062", role="dorm_manager", code=code).status_code == 400
    rows = client.get(invites, params={"role": "dorm_manager"}, headers=admin).json()
    assert [(row["code"], row["status"], row["used_count"]) for row in rows] == [(code, "used", 1)]

    dorm = auth("13800000061")
    assert client.post(invites, headers=dorm, json={"role": "dorm_manager"}).status_code == 403
    base = "/api/dormitory"
    buildings = {}
    for name, student in (("东楼", "student1"), ("西楼", "student2")):
        building = client.post(f"{base}/buildings", headers=admin, json={"name": name}).json()
        buildings[name] = building["id"]
        room = {"building_id": building["id"], "number": "101", "capacity": 2}
        room_id = client.post(f"{base}/rooms", headers=admin, json=room).json()["id"]
        move = {"room_id": room_id, "student_id": seed_users[student], "bed": 1}
        assert client.post(f"{base}/moves", headers=admin, json=move).status_code == 200
    before = client.get(f"{base}/overview", headers=dorm).json()
    assert before["rooms"] == before["students"] == []
    assignment = {"name": "西楼", "manager_id": result.json()["id"]}
    url = f"{base}/buildings/{buildings['西楼']}"
    assert client.put(url, headers=dorm, json=assignment).status_code == 403
    assert client.put(url, headers=admin, json=assignment).status_code == 200
    after = client.get(f"{base}/overview", headers=dorm).json()
    assert [r["name"] for r in after["rooms"]] == ["西楼 101"]
    assert [s["id"] for s in after["students"]] == [seed_users["student2"]]


def test_dorm_invite_wechat_registration(client, auth):
    admin = auth("admin")
    invite = client.post("/api/admin/invite-codes", headers=admin, json={"role": "dorm_manager"}).json()
    with patch("app.services.wx_service.jscode2session", new=AsyncMock(return_value=("dorm-openid", None))):
        ticket = client.post("/api/auth/wx-login", json={"code": "test-code"}).json()["bind_ticket"]
        response = client.post("/api/auth/wx-bind", json={
            "bind_ticket": ticket, "username": "13800000063", "password": "test123456",
            "role": "dorm_manager", "invite_code": invite["code"], "name": "宿管老师",
        })
        assert response.status_code == 200, response.text
        login = client.post("/api/auth/wx-login", json={"code": "test-code"}).json()
        assert login["user"]["role"] == "dorm_manager"
        assert login["user"]["id"] == response.json()["user"]["id"]


def test_register_student_with_valid_invite(client, db, seed_users):
    _create_invite(db, "ABCD1234", role="student", admin_id=seed_users["admin"])
    r = _register(client, "newstudent")
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "student"

    invite = db.query(InviteCode).filter(InviteCode.code == "ABCD1234").first()
    assert invite.status == "used"
    assert invite.used_by is not None
    assert invite.used_at is not None


def test_register_teacher_with_valid_invite(client, db, seed_users):
    _create_invite(db, "TEACH0001", role="teacher", admin_id=seed_users["admin"])
    r = _register(client, "13800000001", role="teacher", code="TEACH0001")
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "teacher"


def test_register_non_student_requires_phone(client, db, seed_users):
    """除学生外，其他角色注册用户名必须为11位手机号。"""
    _create_invite(db, "TEACHPH01", role="teacher", admin_id=seed_users["admin"])
    r = _register(client, "newteacher", role="teacher", code="TEACHPH01")
    assert r.status_code == 400, r.text
    assert "手机号" in r.text


def test_register_rejects_admin_role(client, db, seed_users):
    _create_invite(db, "ADMIN0001", role="teacher", admin_id=seed_users["admin"])
    r = _register(client, "rogue", role="admin", code="ADMIN0001")
    assert r.status_code == 400


def test_admin_invite_allows_admin_register(client, db, seed_users, auth):
    admin = auth("admin")
    r = client.post("/api/admin/invite-codes", json={"role": "admin"}, headers=admin)
    assert r.status_code == 200, r.text
    code = r.json()["code"]
    r = _register(client, "13800000002", role="admin", code=code)
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "admin"


def test_register_without_invite(client, db, seed_users):
    r = _register(client, "noinvite", code="NOPE0001")
    assert r.status_code == 400


def test_register_rejects_role_mismatch(client, db, seed_users):
    _create_invite(db, "STU000001", role="student", admin_id=seed_users["admin"])
    r = _register(client, "teacherwannabe", role="teacher", code="STU000001")
    assert r.status_code == 400


def test_register_rejects_used_invite(client, db, seed_users):
    _create_invite(db, "USED0001", role="student", admin_id=seed_users["admin"])
    assert _register(client, "student_a", code="USED0001").status_code == 200
    r = _register(client, "student_b", code="USED0001")
    assert r.status_code == 400


def test_register_multi_use_invite(client, db, seed_users):
    """max_uses=3 的邀请码可用 3 次，第 4 次拒绝；用满后 status 置为 used。"""
    _create_invite(db, "MULTI001", role="student", admin_id=seed_users["admin"], max_uses=3)
    assert _register(client, "multi_a", code="MULTI001").status_code == 200
    db.expire_all()
    invite = db.query(InviteCode).filter(InviteCode.code == "MULTI001").first()
    assert invite.used_count == 1
    assert invite.status == "active"
    assert _register(client, "multi_b", code="MULTI001").status_code == 200
    assert _register(client, "multi_c", code="MULTI001").status_code == 200
    db.expire_all()
    invite = db.query(InviteCode).filter(InviteCode.code == "MULTI001").first()
    assert invite.used_count == 3
    assert invite.status == "used"
    assert _register(client, "multi_d", code="MULTI001").status_code == 400


def test_admin_create_invite_with_max_uses(client, auth, seed_users):
    admin = auth("admin")
    r = client.post("/api/admin/invite-codes", json={"role": "student", "max_uses": 5}, headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["max_uses"] == 5
    assert r.json()["used_count"] == 0
    # 非法值拒绝
    assert client.post("/api/admin/invite-codes", json={"role": "student", "max_uses": 0}, headers=admin).status_code == 422
    # 缺省为 1（一次性，兼容老行为）
    r = client.post("/api/admin/invite-codes", json={"role": "student"}, headers=admin)
    assert r.status_code == 200, r.text
    assert r.json()["max_uses"] == 1


def test_register_rejects_expired_invite(client, db, seed_users):
    _create_invite(
        db, "EXPIRED1", role="student", admin_id=seed_users["admin"],
        expires_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    r = _register(client, "latecomer", code="EXPIRED1")
    assert r.status_code == 400


def test_register_rejects_duplicate_username(client, db, seed_users):
    _create_invite(db, "DUP00001", role="student", admin_id=seed_users["admin"])
    assert _register(client, "dupuser", code="DUP00001").status_code == 200
    _create_invite(db, "DUP00002", role="student", admin_id=seed_users["admin"])
    r = _register(client, "dupuser", code="DUP00002")
    assert r.status_code == 409


def test_registered_user_can_login(client, db, seed_users):
    _create_invite(db, "LOGIN001", role="student", admin_id=seed_users["admin"])
    _register(client, "loginuser", code="LOGIN001")
    r = client.post(
        "/api/auth/login",
        json={"username": "loginuser", "password": "test123456", **_captcha_fields(client)},
    )
    assert r.status_code == 200, r.text


def test_login_requires_captcha(client, seed_users):
    r = client.post(
        "/api/auth/login",
        json={"username": "student1", "password": "test123456"},
    )
    assert r.status_code == 400
    assert "验证码" in r.text


def test_login_rejects_wrong_captcha(client, seed_users):
    r = client.get("/api/auth/captcha")
    assert r.status_code == 200, r.text
    captcha_id = r.json()["captcha_id"]
    r = client.post(
        "/api/auth/login",
        json={
            "username": "student1",
            "password": "test123456",
            "captcha_id": captcha_id,
            "captcha_code": "WRONG",
        },
    )
    assert r.status_code == 400
    assert "验证码" in r.text


def test_invite_code_requires_admin(client, auth, seed_users):
    r = client.post("/api/admin/invite-codes", json={"role": "student"}, headers=auth("teacher1"))
    assert r.status_code == 403
    r = client.post("/api/admin/invite-codes", json={"role": "student"}, headers=auth("student1"))
    assert r.status_code == 403


def test_admin_creates_and_disables_invite(client, auth, seed_users):
    admin = auth("admin")
    r = client.post("/api/admin/invite-codes", json={"role": "teacher"}, headers=admin)
    assert r.status_code == 200, r.text
    code = r.json()["code"]
    assert len(code) == 8

    list_r = client.get("/api/admin/invite-codes", headers=admin)
    assert list_r.status_code == 200
    assert any(item["code"] == code for item in list_r.json())

    invite_id = r.json()["id"]
    r = client.post(f"/api/admin/invite-codes/{invite_id}/disable", headers=admin)
    assert r.status_code == 200
    # 停用后无法注册（用合法手机号以命中邀请码停用分支）
    assert _register(client, "13800000003", role="teacher", code=code).status_code == 400


def test_admin_stats(client, auth, seed_users):
    admin = auth("admin")
    r = client.get("/api/admin/stats", headers=admin)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["admin_count"] == 1
    assert data["teacher_count"] == 2
    assert data["student_count"] == 3
    assert data["class_count"] == 0

    assert client.get("/api/admin/stats", headers=auth("teacher1")).status_code == 403
    assert client.get("/api/admin/stats", headers=auth("student1")).status_code == 403
    assert client.get("/api/admin/stats").status_code == 401


def test_admin_delete_user_with_no_data(client, auth, seed_users, db):
    from app.core.security import hash_password
    from app.models.user import User

    db.add(User(username="emptyuser", password_hash=hash_password("x123456"), name="空用户", role="student"))
    db.commit()
    uid = db.query(User).filter(User.username == "emptyuser").first().id

    r = client.delete(f"/api/admin/users/{uid}", headers=auth("admin"))
    assert r.status_code == 200, r.text
    assert db.get(User, uid) is None


def test_admin_cannot_delete_self(client, auth, seed_users):
    r = client.delete(f"/api/admin/users/{seed_users['admin']}", headers=auth("admin"))
    assert r.status_code == 400


def test_admin_cannot_delete_user_with_case_data(client, auth, seed_users, db):
    """有关联业务数据（学生总案）的学生/老师删除应返回 409 而不是 500。"""
    from datetime import date

    from app.models.class_ import Class
    from app.models.student_case import CaseCycle, StudentCase

    cyc = CaseCycle(
        name="2026届", grade="高三", school_year="2026",
        starts_on=date(2026, 8, 1), ends_on=date(2027, 7, 31),
    )
    db.add(cyc)
    db.commit()
    cls = Class(name="高三1班", grade="高三", teacher_id=seed_users["teacher1"])
    db.add(cls)
    db.commit()
    db.add(StudentCase(
        cycle_id=cyc.id, student_id=seed_users["student1"],
        class_id=cls.id, owner_teacher_id=seed_users["teacher1"],
    ))
    db.commit()

    admin = auth("admin")
    r = client.delete(f"/api/admin/users/{seed_users['student1']}", headers=admin)
    assert r.status_code == 409, r.text
    r = client.delete(f"/api/admin/users/{seed_users['teacher1']}", headers=admin)
    assert r.status_code == 409, r.text
    # 无关联数据的学生仍可删除
    r = client.delete(f"/api/admin/users/{seed_users['student2']}", headers=admin)
    assert r.status_code == 200, r.text
