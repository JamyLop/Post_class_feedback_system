from datetime import timedelta

import pytest

from app.models.class_ import Class, ClassStudent, StudentGuardian
from app.models.dormitory import DormRecord, DormRoom, DormStay
from app.models.student_case import CaseCycle, CaseStudentProfile, StudentCase
from app.models.user import User
from app.services.monthly_sms_schedule import school_now


@pytest.fixture
def campus(client, db, seed_users, auth):
    ids = seed_users
    today = school_now().date()
    for name, role in [("dorm1", "dorm_manager"), ("dorm2", "dorm_manager"), ("subject", "subject_teacher")]:
        u = User(
            username=name, name=name, role=role, password_hash=db.get(User, ids["teacher1"]).password_hash
        )
        db.add(u)
        db.flush()
        ids[name] = u.id
    cls = Class(name="一班", grade="高三", teacher_id=ids["teacher1"])
    cycle = CaseCycle(name="新学期", school_year="2026", starts_on=today, ends_on=today + timedelta(days=90))
    db.add_all([cls, cycle])
    db.flush()
    sid = ids["student1"]
    case = StudentCase(cycle_id=cycle.id, class_id=cls.id, student_id=sid, owner_teacher_id=cls.teacher_id)
    db.add_all(
        [
            case,
            ClassStudent(class_id=cls.id, student_id=sid),
            StudentGuardian(parent_id=ids["parent1"], student_id=sid),
        ]
    )
    db.flush()
    db.add(CaseStudentProfile(student_case_id=case.id, dorm_number="旧宿舍"))
    db.commit()
    headers = {}

    def call(who, path="overview", code=200, **body):
        if who not in headers:
            headers[who] = auth(who)
        method = "GET" if not body else "PUT" if "/" in path else "POST"
        res = client.request(method, "/api/dormitory/" + path, headers=headers[who], json=body or None)
        assert res.status_code == code, res.text
        return res.json()

    for i in (1, 2):
        bid = call("admin", "buildings", name=f"{i}号楼", manager_id=ids[f"dorm{i}"])["id"]
        rid = call("admin", "rooms", building_id=bid, number="101", capacity=2)["id"]
        ids[f"room{i}"] = rid
        ids[f"stay{i}"] = call("admin", "moves", student_id=ids[f"student{i}"], room_id=rid, bed=1)["id"]
    return call, ids, today.isoformat()


def test_scope_and_move(campus, db, client, auth):
    call, ids, _ = campus
    for who in ("teacher1", "student1", "parent1", "dorm1"):
        assert [s["id"] for s in call(who)["students"]] == [ids["student1"]]
    assert call("teacher2")["students"] == []
    assert client.get("/api/users?role=student", headers=auth("dorm1")).status_code == 403
    call("subject", code=403)
    call("deyu1", "moves", 403, student_id=ids["student1"])
    call("admin", "moves", 422, student_id=ids["student3"], room_id=ids["room1"], bed=3)
    call("admin", "moves", 409, student_id=ids["student3"], room_id=ids["room1"], bed=1)
    move = {"student_id": ids["student1"], "stay_id": ids["stay1"]}
    call("admin", "moves", 409, **move, room_id=ids["room2"], bed=1)
    assert call("student1")["students"][0]["stay_id"] == ids["stay1"]
    new = call("admin", "moves", **move, room_id=ids["room2"], bed=2)["id"]
    call("admin", "moves", 409, **move)
    db.expire_all()
    assert db.query(CaseStudentProfile).one().dorm_number == "2号楼 101"
    assert db.get(User, ids["student1"]).dorm_number == "2号楼 101"
    call("admin", "moves", student_id=ids["student1"], stay_id=new)
    db.expire_all()
    assert not db.query(CaseStudentProfile).one().dorm_number
    assert not call("parent1")["students"]


def test_roster_beds_and_class_labels(campus, db):
    call, ids, _ = campus
    room = db.get(DormRoom, ids["room1"])
    room.bed_numbers = [1, 4]
    db.get(DormStay, ids["stay1"]).roster_class = "原表班级"
    db.get(DormStay, ids["stay2"]).roster_class = "外部班级"
    closed = DormRoom(building_id=room.building_id, number="102", capacity=0, bed_numbers=[])
    db.add(closed)
    db.commit()
    view = call("admin")
    free = {r["id"]: r["free"] for r in view["rooms"]}
    assert free[room.id] == [4] and free[closed.id] == []
    labels = {s["id"]: s["classes"] for s in view["students"]}
    assert labels[ids["student1"]] == "一班"
    assert labels[ids["student2"]] == "外部班级"
    assert call("student2")["students"][0]["classes"] == ""
    assert [s["id"] for s in call("teacher1")["students"]] == [ids["student1"]]
    call("admin", "moves", 422, student_id=ids["student3"], room_id=room.id, bed=2)
    call("admin", "moves", 422, student_id=ids["student3"], room_id=closed.id, bed=1)
    call("admin", "moves", student_id=ids["student2"], stay_id=ids["stay2"], room_id=room.id, bed=4)
    view = call("admin")
    assert next(r for r in view["rooms"] if r["id"] == room.id)["free"] == []
    assert next(s for s in view["students"] if s["id"] == ids["student2"])["classes"] == "外部班级"


def test_direct_check_without_reason(campus):
    call, ids, day = campus
    body = dict(day=day, stay_id=ids["stay1"], kind="evening", status="on_leave")
    for who in ("teacher1", "student1", "parent1", "dorm2", "deyu1"):
        call(who, "records", 403, **body)
    check_id = call("dorm1", "records", **body)["id"]
    call("dorm1", "records", 409, **body)
    student = call("dorm1")["students"][0]
    assert student["marks"] == {"evening": "on_leave"}
    assert student["check_ids"] == {"evening": check_id}
    assert call("student1")["records"] == []
    assert not call("teacher1")["records"][0]["actions"]
    path = f"checks/{check_id}"
    call("dorm2", path, 403, previous="on_leave", status="present")
    call("dorm1", path, previous="on_leave", status="present")
    call("dorm1", path, 409, previous="on_leave", status="present")
    call("admin", path, 422, previous="present", status="absent")
    call("admin", path, previous="present", status="on_leave")
    assert len(call("dorm1")["records"]) == 1
    leave_id = call("student1", "records", stay_id=ids["stay1"], day=day, through=day,
                    kind="leave", note="申请住宿假")["id"]
    call("teacher1", f"records/{leave_id}", status="approved")
    student = call("dorm1")["students"][0]
    assert student["marks"] == {"evening": "on_leave"}
    assert not student["check_ids"]
    call("admin", path, 409, previous="on_leave", status="present")
    call("admin", "records", 422, **{**body, "kind": "morning"})


def test_records(campus):
    call, ids, day = campus
    entry = {"day": day, "stay_id": ids["stay1"]}
    mark = dict(**entry, kind="evening", status="absent")
    for who in ("student1", "teacher1", "dorm2", "parent1", "deyu1"):
        call(who, "records", 403, **mark)
    rid = call("dorm1", "records", **mark)["id"]
    call("dorm1", "records", 409, **mark)
    call("teacher2", f"records/{rid}", 403, status="done", reply="核实")
    call("teacher1", f"records/{rid}", status="done", reply="已联系")
    assert call("teacher1")["students"][0]["stats"]["absent"] == 1
    call("dorm1", "records", **entry, kind="discipline", note="内部跟进")
    call("dorm1", "records", room_id=ids["room1"], day=day, kind="hygiene", status="passed")
    assert call("student1")["records"] == []
    leave = dict(**entry, kind="leave", through=day, note="外出")
    call("parent1", "records", 403, **leave)
    lid = call("student1", "records", **leave)["id"]
    call("student1", "records", 409, **leave)
    call("dorm1", f"records/{lid}", 403, status="approved")
    call("teacher1", f"records/{lid}", status="approved")
    assert call("dorm1")["students"][0]["marks"] == {"evening": "absent"}
    assert call("student1")["records"][0]["status"] == "approved"
    assert call("parent1")["records"] == []


def test_room_check_and_correction(campus, db, client, auth):
    call, ids, day = campus
    third = call("admin", "moves", student_id=ids["student3"], room_id=ids["room1"], bed=2)["id"]
    check = {"room_id": ids["room1"], "day": day, "kind": "evening", "stay_ids": [ids["stay1"], third]}
    call("dorm2", "room-checks", 403, **check)
    call("dorm1", "room-checks", 409, **{**check, "stay_ids": [ids["stay2"]]})
    leave = call(
        "student1", "records", kind="leave", day=day, through=day, stay_id=ids["stay1"], note="请假"
    )["id"]
    call("teacher1", f"records/{leave}", status="approved")
    assert call("dorm1", "room-checks", **check)["count"] == 1
    assert call("dorm1", "room-checks", **check)["count"] == 0
    rid = call("dorm1")["records"][0]["id"]
    correction = {"previous": "present", "status": "late", "note": "迟归补记"}
    call("dorm2", f"checks/{rid}", 403, **correction)
    call("dorm1", f"checks/{rid}", **correction)
    call("dorm1", f"checks/{rid}", 409, **correction)
    call("dorm1", "moves", 403, student_id=ids["student3"], stay_id=third, room_id=ids["room2"], bed=2)
    call("dorm1", "moves", student_id=ids["student3"], stay_id=third)
    summary = call("teacher1", f"overview?student_id={ids['student1']}")
    assert summary["records"] == [] and summary["students"][0]["marks"]["evening"] == "excused"
    assert not call("teacher2", f"overview?student_id={ids['student1']}")["students"]
    case_id = db.query(StudentCase).one().id
    response = client.put(
        f"/api/student-cases/{case_id}/student-profile",
        headers=auth("teacher1"),
        json={"dorm_number": "旧客户端覆盖", "student_name": "张三"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["dorm_number"] == "1号楼 101"
    assert response.json()["dorm_managed"] is True


def test_retired_repairs_are_inaccessible(campus, db):
    call, ids, day = campus
    entry = {"day": day, "stay_id": ids["stay1"], "kind": "repair", "note": "旧报修"}
    call("student1", "records", 422, **entry)
    call("admin", "records", 422, **entry)
    old = DormRecord(**entry, room_id=ids["room1"], actor_id=ids["student1"], status="pending")
    db.add(old)
    db.commit()
    for who in ("admin", "teacher1", "dorm1", "deyu1", "student1"):
        data = call(who)
        assert not data["records"]
        assert all("repair" not in s["stats"] for s in data["students"])
    call("dorm1", f"records/{old.id}", 422, status="working")
    call("admin", f"records/{old.id}", 403, status="done", reply="处理")
    db.refresh(old)
    assert old.status == "pending"


def test_night_history_scope_and_moves(campus, db):
    call, ids, today = campus
    sid = ids["student1"]
    path = f"students/{sid}/night-history?start={today}&end={today}"
    for who in ("student1", "parent1", "subject", "teacher2", "dorm2"):
        call(who, path, 403)
    call("dorm1", "records", kind="evening", status="present", day=today, stay_id=ids["stay1"])
    new = call("admin", "moves", student_id=sid, stay_id=ids["stay1"], room_id=ids["room2"], bed=2)["id"]
    call("dorm2", "records", kind="evening", status="on_leave", day=today, stay_id=new)
    call("admin", "moves", student_id=sid, stay_id=new)
    first = {"day": today, "location": "1号楼 101 · 1床", "status": "present"}
    second = {"day": today, "location": "2号楼 101 · 2床", "status": "on_leave"}
    assert call("dorm1", path)["rows"] == [first]
    assert call("dorm2", path)["rows"] == [second]
    for who in ("teacher1", "admin", "deyu1"):
        assert call(who, path)["rows"] == [second, first]
    db.query(ClassStudent).filter_by(student_id=sid).delete()
    db.commit()
    call("teacher1", path, 403)


def test_night_history_dates_leave_and_retired_morning(campus, db):
    call, ids, today = campus
    now = school_now()
    day = now.date()
    path = f"students/{ids['student1']}/night-history"
    stay = db.get(DormStay, ids["stay1"])
    stay.created_at = now - timedelta(days=4)
    fields = dict(stay_id=stay.id, room_id=stay.room_id, actor_id=ids["admin"])
    old = DormRecord(**fields, kind="morning", status="absent", day=day)
    db.add_all([
        old,
        DormRecord(**fields, kind="evening", status="late", day=day - timedelta(days=3)),
        DormRecord(**fields, kind="evening", status="present", day=day - timedelta(days=1)),
        DormRecord(**fields, kind="leave", status="approved", day=day - timedelta(days=4),
                   through=day - timedelta(days=2), note="事由不可见"),
    ])
    db.commit()
    call("admin", "records", 422, kind="morning", day=today, stay_id=stay.id, status="present")
    call("admin", "room-checks", 422, kind="morning", day=today, room_id=stay.room_id, stay_ids=[stay.id])
    call("admin", f"checks/{old.id}", 403, previous="absent", status="present", note="更正")
    view = call("admin")
    assert view["shift"] == "evening" and all(r["kind"] != "morning" for r in view["records"])
    assert all("absent" not in s["stats"] for s in view["students"])
    assert all(not s["marks"] for s in view["students"])
    rows = call("dorm1", f"{path}?start={day - timedelta(days=3)}&end={today}")["rows"]
    assert [r["status"] for r in rows] == ["unchecked", "present", "excused", "late"]
    assert [r["day"] for r in rows] == [(day - timedelta(days=i)).isoformat() for i in range(4)]
    assert "事由不可见" not in str(rows)
    assert not call("admin", f"{path}?start={day - timedelta(days=9)}&end={day - timedelta(days=5)}")["rows"]
    call("admin", f"{path}?start={day - timedelta(days=366)}&end={today}", 422)
    call("admin", f"{path}?start={today}&end={day - timedelta(days=1)}", 422)
    call("admin", f"{path}?start={today}&end={day + timedelta(days=1)}", 422)
