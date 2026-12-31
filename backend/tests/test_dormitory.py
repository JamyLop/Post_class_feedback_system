from datetime import timedelta

import pytest

from app.models.class_ import Class, ClassStudent, ClassTeacher, StudentGuardian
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
        rid = call("admin", "rooms", building_id=bid, number="101")["id"]
        ids[f"room{i}"] = rid
        ids[f"stay{i}"] = call("admin", "moves", student_id=ids[f"student{i}"], room_id=rid, bed=1)["id"]
    return call, ids, today.isoformat()


def test_deyu_has_same_dormitory_permissions_as_admin(campus, client, auth, db):
    call, ids, day = campus
    view = call("deyu1")
    assert view == call("admin")
    assert view["setup"] and view["operate"] and view["request"]
    assert {m["id"] for m in view["managers"]} == {ids["dorm1"], ids["dorm2"]}
    assert [s["number"] for s in view["students"] if not s["stay_id"]] == ["student3"]
    single = call("deyu1", f"overview?student_id={ids['student1']}")
    assert not single["setup"] and not single["buildings"] and not single["managers"]
    assert client.get("/api/admin/invite-codes", headers=auth("deyu1")).status_code == 403

    bid = call("deyu1", "buildings", name="新楼", manager_id=ids["dorm1"])["id"]
    room = dict(building_id=bid, number="301", capacity=4)
    rid = call("deyu1", "rooms", **room)["id"]
    assert rid in {r["id"] for r in call("dorm1")["rooms"]}
    path = f"buildings/{bid}"
    call("deyu1", path, 422, name="新楼", manager_id=ids["teacher1"])
    call("deyu1", path, name="新楼", manager_id=ids["dorm2"])
    assert rid not in {r["id"] for r in call("dorm1")["rooms"]}
    assert rid in {r["id"] for r in call("dorm2")["rooms"]}
    assert next(b for b in call("admin")["buildings"] if b["id"] == bid)["manager_id"] == ids["dorm2"]
    for who in ("dorm1", "teacher1", "student1", "parent1"):
        other = call(who)
        assert not other["setup"] and not other["managers"] and not other["buildings"]
        call(who, "buildings", 403, name="越权楼栋")
        call(who, "rooms", 403, **room)
        call(who, path, 403, name="新楼", manager_id=ids["dorm1"])

    sid = ids["student3"]
    stay = call("deyu1", "moves", student_id=sid, room_id=rid, bed=1)["id"]
    check = call("deyu1", "records", stay_id=stay, kind="evening", day=day, status="present")["id"]
    call("deyu1", f"checks/{check}", previous="present", status="on_leave")
    assert db.get(DormRecord, check).actor_id == ids["deyu1"]
    batch = call("deyu1", "room-checks", room_id=ids["room1"], day=day, kind="evening", stay_ids=[ids["stay1"]])
    assert batch["count"] == 1
    hygiene = call("deyu1", "records", kind="hygiene", room_id=rid, day=day, status="failed", note="待整改")
    discipline = call("deyu1", "records", kind="discipline", stay_id=stay, day=day, note="待跟进")
    leave = call("student1", "records", kind="leave", day=day, through=day, stay_id=ids["stay1"], note="住宿请假")
    assert call("deyu1") == call("admin")
    for item in (hygiene, discipline):
        call("deyu1", f"records/{item['id']}", status="done", reply="已处理")
    call("deyu1", f"records/{leave['id']}", status="approved")
    moved = call("deyu1", "moves", student_id=sid, stay_id=stay, room_id=ids["room1"], bed=2)["id"]
    call("deyu1", "moves", student_id=sid, stay_id=moved)
    assert db.get(DormStay, moved).ended_at is not None


def test_rooms_have_four_beds(campus):
    call, ids, _ = campus
    overview = call("admin")
    room = next(r for r in overview["rooms"] if r["id"] == ids["room1"])
    assert room["capacity"] == 4 and room["free"] == [2, 3, 4]
    bid = overview["buildings"][0]["id"]
    for size in (1, 2, 3, 5):
        call("admin", "rooms", 422, building_id=bid, number="102", capacity=size)
    rid = call("admin", "rooms", building_id=bid, number="102", capacity="4")["id"]
    assert next(r["free"] for r in call("teacher1", "free-beds") if r["id"] == rid) == [1, 2, 3, 4]


def test_staff_beds_excluded_from_students_and_checks(campus, db):
    call, ids, day = campus
    room = db.get(DormRoom, ids["room1"])
    room.staff_beds = {"2": "示例老师"}
    closed = DormRoom(building_id=room.building_id, number="208", bed_numbers=[], staff_beds={"1": "宿管"})
    db.add(closed)
    db.commit()
    manager = call("dorm1")
    rooms = {r["id"]: r for r in manager["rooms"]}
    assert rooms[room.id]["staff_beds"] == {"2": "示例老师"}
    assert rooms[room.id]["free"] == [3, 4] and not rooms[room.id]["reserved"]
    assert rooms[closed.id]["reserved"] == [2, 3, 4] and not rooms[closed.id]["free"]
    assert [s["id"] for s in manager["students"]] == [ids["student1"]]
    for who in ("parent1", "student1", "teacher1", "dorm2"):
        assert "示例老师" not in str(call(who))
    free = {r["id"]: r["free"] for r in call("teacher1", "free-beds")}
    assert free[room.id] == [3, 4] and closed.id not in free
    call("admin", "moves", 422, student_id=ids["student3"], room_id=room.id, bed=2)
    for kind in ("noon", "evening"):
        path = f"attendance?day={day}&kind={kind}"
        row, = call("dorm1", path)["rows"]
        assert row["expected"] == row["unchecked"] == 1
        result = call("dorm1", "room-checks", room_id=room.id, kind=kind, day=day, stay_ids=[ids["stay1"]])
        assert result["count"] == 1
        row, = call("dorm1", path)["rows"]
        assert row["actual"] == 1 and row["unchecked"] == 0


def test_staff_assign_move_checkout_and_attendance(campus, db):
    call, ids, day = campus
    r1, r2 = ids["room1"], ids["room2"]
    body = dict(action="assign", room_id=r1, bed=2, staff_id=ids["teacher1"])
    before = [call("admin", f"attendance?day={day}&kind={k}") for k in ("noon", "evening")]
    for who in ("teacher1", "subject", "student1", "parent1"):
        call(who, "staff-options", 403)
        call(who, "staff-beds", 403, **body)
    options = call("dorm1", "staff-options")
    assert all(set(o) == {"id", "name", "role"} for o in options)
    assert {ids["teacher1"], ids["subject"], ids["dorm2"]} <= {o["id"] for o in options}
    for who in ("student1", "parent1"):
        call("admin", "staff-beds", 422, **{**body, "staff_id": ids[who]})
    call("dorm2", "staff-beds", 403, **body)
    call("dorm1", "staff-beds", 409, **{**body, "bed": 1})
    call("dorm1", "staff-beds", **body)
    assert ids["teacher1"] not in {o["id"] for o in call("deyu1", "staff-options")}
    call("admin", "staff-beds", 409, **{**body, "room_id": r2})
    call("admin", "staff-beds", 409, **{**body, "staff_id": ids["teacher2"]})
    call("admin", "moves", 422, student_id=ids["student3"], room_id=r1, bed=2)
    room, = call("dorm1")["rooms"]
    assert room["free"] == [3, 4] and room["staff_beds"] == {"2": "王老师"}
    assert next(r for r in call("teacher1", "free-beds") if r["id"] == r1)["free"] == [3, 4]
    assert before == [call("admin", f"attendance?day={day}&kind={k}") for k in ("noon", "evening")]
    ref = room["staff_slots"][0]["ref"]
    source = dict(source_room_id=r1, source_bed=2, previous=ref)
    move = dict(action="move", **source, room_id=r2, bed=3)
    for who in ("dorm1", "dorm2"):
        call(who, "staff-beds", 403, **move)
    call("admin", "staff-beds", 409, **{**move, "bed": 1})
    assert call("dorm1")["rooms"][0]["staff_beds"] == {"2": "王老师"}
    call("deyu1", "staff-beds", **move)
    assert call("dorm1")["rooms"][0]["free"] == [2, 3, 4]
    slot, = call("dorm2")["rooms"][0]["staff_slots"]
    assert slot["staff_id"] == ids["teacher1"] and slot["bed"] == 3
    call("admin", "staff-beds", 409, action="checkout", **source)
    call("dorm2", "staff-beds", action="checkout", source_room_id=r2, source_bed=3, previous=slot["ref"])
    assert call("dorm2")["rooms"][0]["free"] == [2, 3, 4]
    call("admin", "staff-beds", **body)
    call("admin", "staff-beds", 409, action="checkout", **source)
    assert db.query(DormStay).count() == 2 and db.query(DormRecord).count() == 0


def test_legacy_staff_link_and_release(campus, db):
    call, ids, _ = campus
    room = db.get(DormRoom, ids["room1"])
    room.staff_beds = {"2": "老师", "4": "宿管"}
    room.bed_numbers = [1, 3]
    db.commit()
    slot, other = call("dorm1")["rooms"][0]["staff_slots"]
    assert slot["staff_id"] is None and other["name"] == "宿管"
    bind = dict(action="bind", source_room_id=room.id, source_bed=2, previous=slot["ref"], staff_id=ids["subject"])
    call("dorm1", "staff-beds", **bind)
    call("admin", "staff-beds", 409, **bind)
    slot, other = call("dorm1")["rooms"][0]["staff_slots"]
    assert slot["staff_id"] == ids["subject"]
    call("dorm1", "staff-beds", action="move", source_room_id=room.id, source_bed=2,
         previous=slot["ref"], room_id=room.id, bed=3)
    call("dorm1", "staff-beds", action="checkout", source_room_id=room.id, source_bed=4, previous=other["ref"])
    current, = call("dorm1")["rooms"]
    assert current["free"] == [2, 4] and current["staff_beds"] == {"3": "subject"}


def test_scope_and_move(campus, db, client, auth):
    call, ids, _ = campus
    for who in ("teacher1", "student1", "parent1", "dorm1"):
        assert [s["id"] for s in call(who)["students"]] == [ids["student1"]]
    student = call("teacher1")["students"][0]
    assert (student["building_name"], student["room_number"], student["bed"]) == ("1号楼", "101", 1)
    assert call("teacher2")["students"] == []
    assert client.get("/api/users?role=student", headers=auth("dorm1")).status_code == 403
    call("subject", code=403)
    call("teacher1", "moves", 403, student_id=ids["student1"])
    call("admin", "moves", 422, student_id=ids["student3"], room_id=ids["room1"], bed=5)
    call("admin", "moves", 409, student_id=ids["student3"], room_id=ids["room1"], bed=1)
    move = {"student_id": ids["student1"], "stay_id": ids["stay1"]}
    call("admin", "moves", 409, **move, room_id=ids["room2"], bed=1)
    assert call("student1")["students"][0]["stay_id"] == ids["stay1"]
    new = call("admin", "moves", **move, room_id=ids["room2"], bed=2)["id"]
    call("admin", "moves", 409, **move)
    db.expire_all()
    assert db.query(CaseStudentProfile).one().dorm_number == "2号楼 101"
    assert db.get(User, ids["student1"]).dorm_number == "2号楼 101"
    assert db.get(User, ids["student1"]).residence_type == "boarding"
    call("admin", "moves", student_id=ids["student1"], stay_id=new)
    db.expire_all()
    assert not db.query(CaseStudentProfile).one().dorm_number
    assert db.get(User, ids["student1"]).residence_type is None
    assert not call("parent1")["students"]


def test_roster_beds_and_class_labels(campus, db):
    call, ids, _ = campus
    room = db.get(DormRoom, ids["room1"])
    room.bed_numbers = [1, 4]
    db.get(DormStay, ids["stay1"]).roster_class = "原表班级"
    db.get(DormStay, ids["stay2"]).roster_class = "外部班级"
    closed = DormRoom(building_id=room.building_id, number="102", bed_numbers=[])
    db.add(closed)
    db.commit()
    view = call("admin")
    assert all(r["capacity"] == 4 for r in view["rooms"])
    reserved = {r["id"]: r["reserved"] for r in view["rooms"]}
    assert reserved[room.id] == [2, 3] and reserved[closed.id] == [1, 2, 3, 4]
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
    for who in ("teacher1", "student1", "parent1", "dorm2"):
        call(who, "records", 403, **body)
    check_id = call("dorm1", "records", **body)["id"]
    call("dorm1", "records", 409, **body)
    student = call("dorm1")["students"][0]
    assert student["marks"] == {"evening": "on_leave"}
    assert student["check_ids"] == {"evening": check_id}
    assert call("student1")["records"] == []
    assert call("teacher1")["records"][0]["actions"] == ["explain"]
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
    assert student["marks"] == {"noon": "excused", "evening": "on_leave"}
    assert not student["check_ids"]
    call("admin", path, 409, previous="on_leave", status="present")
    call("admin", "records", 422, **{**body, "kind": "morning"})


def test_records(campus):
    call, ids, day = campus
    entry = {"day": day, "stay_id": ids["stay1"]}
    mark = dict(**entry, kind="evening", status="absent")
    for who in ("student1", "teacher1", "dorm2", "parent1"):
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
    assert call("dorm1")["students"][0]["marks"] == {"noon": "excused", "evening": "absent"}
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
    assert summary["records"] == []
    assert summary["students"][0]["marks"] == {"noon": "excused", "evening": "excused"}
    call("dorm1", "records", 409, kind="noon", stay_id=ids["stay1"], day=day, status="present")
    assert call("dorm1", "room-checks", kind="noon", room_id=ids["room1"], day=day,
                stay_ids=[ids["stay1"]])["count"] == 0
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


def test_attendance_scope_and_totals(campus, db):
    call, ids, day = campus
    path = f"attendance?day={day}"
    cls = db.query(Class).one()
    db.add(ClassTeacher(class_id=cls.id, teacher_id=ids["teacher2"], role="head_teacher"))
    db.get(User, ids["student3"]).residence_type = "day"
    for key in ("student2", "student3"):
        db.add(ClassStudent(class_id=cls.id, student_id=ids[key]))
    extra = Class(name="短期", grade=cls.grade, class_type="短期班", teacher_id=cls.teacher_id)
    db.add(extra)
    db.flush()
    db.add(ClassStudent(class_id=extra.id, student_id=ids["student1"]))
    db.commit()
    for role in ("student1", "parent1", "subject"):
        call(role, path, 403)
    call("admin", f"attendance?day={school_now().date() + timedelta(days=1)}", 422)
    assert call("admin", path)["rows"][0]["unchecked"] == 2
    call("dorm1", "records", kind="evening", stay_id=ids["stay1"], day=day, status="late")
    call("dorm2", "records", kind="evening", stay_id=ids["stay2"], day=day, status="on_leave")
    for who in ("admin", "deyu1", "teacher1", "teacher2"):
        assert call(who, path)["rows"] == [dict(
            name="一班（王老师）（李老师）", expected=3, actual=1, day=1, late=1, leave=1,
            unchecked=0, absent=0, late_names=["张三"], leave_names=["李四（待补理由）" if who in ("deyu1", "admin") else "李四"], absent_names=[],
        )]
    scoped = call("dorm1", path)
    assert scoped == dict(day=day, kind="evening", scope="所管楼栋", counts_only=True, include_day=False, rows=[dict(
        name="一班（王老师）（李老师）", expected=1, actual=1, day=0, late=1, leave=0,
        unchecked=0, absent=0, late_names=[], leave_names=[], absent_names=[],
    )])
    other, = call("dorm2", path)["rows"]
    assert (other["expected"], other["actual"], other["leave"], other["leave_names"]) == (1, 0, 1, [])
    moved = call("admin", "moves", student_id=ids["student1"], stay_id=ids["stay1"],
                 room_id=ids["room2"], bed=2)["id"]
    call("dorm2", "records", kind="evening", stay_id=moved, day=day, status="present")
    row, = call("admin", path)["rows"]
    assert (row["expected"], row["actual"], row["late"]) == (3, 1, 0)
    row, = call("dorm2", path)["rows"]
    assert (row["expected"], row["actual"], row["late"], row["leave"]) == (2, 1, 0, 1)


def test_dorm_attendance_groups_only_managed_residents(campus, db):
    call, ids, day = campus
    stay = call("admin", "moves", student_id=ids["student3"], room_id=ids["room1"], bed=2)["id"]
    db.get(DormStay, stay).roster_class = "导入班"
    db.commit()
    call("dorm1", "records", kind="evening", stay_id=stay, day=day, status="absent")
    rows = call("dorm1", f"attendance?day={day}")["rows"]
    assert len(rows) == 2
    assert {r["name"]: (r["expected"], r["unchecked"], r["absent"]) for r in rows} == {
        "一班（王老师）": (1, 1, 0), "导入班": (1, 0, 1),
    }
    assert all(not r["absent_names"] for r in rows)


def test_attendance_history(campus, db):
    call, ids, _ = campus
    now = school_now()
    day = now.date() - timedelta(days=2)
    path = f"attendance?day={day}"
    stay = db.get(DormStay, ids["stay2"])
    stay.roster_class = "导入班"
    stay.created_at = now - timedelta(days=4)
    stay.ended_at = now - timedelta(days=1)
    fields = dict(stay_id=stay.id, room_id=stay.room_id, actor_id=ids["admin"], day=day)
    db.add(DormRecord(**fields, kind="leave", through=day, status="approved", note="假条隐私"))
    db.add(DormRecord(**fields, kind="morning", status="present"))
    db.commit()
    assert not call("teacher1", path)["rows"]
    assert not call("dorm1", path)["rows"]
    row, = call("deyu1", path)["rows"]
    assert row["name"] == "导入班" and row["leave"] == 1 and "假条隐私" not in str(row)
    db.add(DormRecord(**fields, kind="evening", status="absent"))
    db.commit()
    row, = call("dorm2", path)["rows"]
    assert row["name"] == "导入班" and row["expected"] == 1 and row["actual"] == 0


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


def test_noon_and_evening_are_independent(campus):
    call, ids, day = campus
    stay = ids["stay1"]
    entry = dict(kind="noon", day=day, stay_id=stay, status="on_leave")
    for who in ("teacher1", "dorm2", "student1"):
        call(who, "records", 403, **entry)
    noon = call("dorm1", "records", **entry)["id"]
    call("dorm1", "records", 409, **entry)
    batch = dict(day=day, room_id=ids["room1"], stay_ids=[stay])
    assert call("dorm1", "room-checks", kind="evening", **batch)["count"] == 1
    assert call("dorm1", "room-checks", kind="noon", **batch)["count"] == 0
    student = call("dorm1")["students"][0]
    assert student["marks"] == {"noon": "on_leave", "evening": "present"}
    assert student["check_ids"]["noon"] == noon != student["check_ids"]["evening"]
    call("teacher1", f"records/{noon}", status="explain", reply="午间外出")
    report = f"attendance?day={day}"
    assert "午间外出" in str(call("admin", report + "&kind=noon"))
    assert "午间外出" not in str(call("admin", report))
    noon_report = call("dorm1", report + "&kind=noon")
    assert "午间外出" not in str(noon_report) and noon_report["rows"][0]["leave"] == 1
    assert call("dorm1", report)["rows"][0]["actual"] == 1
    history = f"students/{ids['student1']}/night-history?start={day}&end={day}"
    assert call("teacher1", history + "&kind=noon")["rows"][0]["status"] == "on_leave"
    assert call("teacher1", history)["rows"][0]["status"] == "present"
    call("dorm2", history + "&kind=noon", 403)
    for path in (history, report):
        call("admin", path + "&kind=morning", 422)
    call("dorm1", f"checks/{noon}", previous="on_leave", status="present")
    assert "午间外出" not in str(call("admin", report + "&kind=noon"))
    call("dorm1", f"checks/{noon}", previous="present", status="absent", note="复核")
    call("teacher1", f"records/{noon}", status="done", reply="已跟进")
    student = call("dorm1")["students"][0]
    assert student["marks"] == {"noon": "absent", "evening": "present"}
    assert student["stats"]["absent"] == 1
    assert call("dorm2", "room-checks", kind="noon", day=day, room_id=ids["room2"],
                stay_ids=[ids["stay2"]])["count"] == 1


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


def test_leave_reason_and_export(campus):
    call, ids, day = campus
    rid = call("dorm1", "records", stay_id=ids["stay1"], day=day, kind="evening", status="on_leave")["id"]
    path = f"records/{rid}"
    for role in ("admin", "deyu1", "dorm1", "teacher2", "student1"):
        call(role, path, 403, status="explain", reply="无权补充")
    call("teacher1", path, 422, status="explain", reply=" ")
    assert call("teacher1", "overview?day=2025-01-01")["records"][0]["actions"] == ["explain"]
    call("teacher1", path, status="explain", reply="回家探亲")
    call("teacher1", path, 403, status="explain", reply="重复")
    assert not call("teacher1")["records"][0]["actions"]
    assert call("deyu1")["records"][0]["leave_reason"] == "回家探亲"
    report = f"attendance?day={day}"
    assert "回家探亲" in str(call("deyu1", report))
    assert call("admin", report) == call("deyu1", report)
    assert call("admin")["leave_summary"] and call("deyu1")["leave_summary"]
    for who in ("dorm1", "teacher2"):
        assert "回家探亲" not in str(call(who))
        assert "回家探亲" not in str(call(who, report))
    assert call("dorm1", report)["rows"][0]["actual"] == 0
    call("dorm1", f"checks/{rid}", previous="on_leave", status="present")
    assert "回家探亲" not in str(call("deyu1", report))
    call("dorm1", f"checks/{rid}", previous="present", status="on_leave")
    assert call("teacher1")["records"][0]["actions"] == ["explain"]


def test_teacher_assignment_and_transfer(campus, db):
    call, ids, _ = campus
    sid = ids["student3"]
    db.add(ClassStudent(class_id=db.query(Class).one().id, student_id=sid))
    db.commit()
    assert sid in {s["id"] for s in call("teacher1")["students"]}
    assert "张三" not in str(call("teacher1", "free-beds"))
    call("teacher2", "moves", 403, student_id=sid, room_id=ids["room1"], bed=2)
    stay = call("teacher1", "moves", student_id=sid, room_id=ids["room1"], bed=2)["id"]
    target = dict(stay_id=stay, room_id=ids["room2"], bed=2)
    call("teacher1", "moves", 403, student_id=sid, **target)
    call("teacher1", "moves", 403, student_id=sid, stay_id=stay)
    call("teacher2", "transfers", 403, **target)
    rid = call("teacher1", "transfers", **target)["id"]
    call("teacher1", "transfers", 409, **target)
    item = call("deyu1")["records"][0]
    assert "→ 2号楼 101 · 2床" in item["location"]
    assert item["applicant"] == "王老师" and item["classes"] == "一班"
    assert not call("admin")["records"][0]["actions"]
    assert not call("dorm2")["records"]
    for who in ("teacher1", "admin", "dorm1"):
        call(who, f"records/{rid}", 403, status="approved")
    call("deyu1", f"records/{rid}", status="rejected", reply="暂缓")
    assert db.get(DormStay, stay).ended_at is None
    rid = call("teacher1", "transfers", **target)["id"]
    call("deyu1", f"records/{rid}", status="approved")
    call("deyu1", f"records/{rid}", 403, status="approved")
    assert db.query(DormStay).filter_by(student_id=sid, ended_at=None).one().room_id == ids["room2"]
    assert db.get(User, sid).dorm_number == "2号楼 101"


def test_transfer_bed_taken_or_stay_ended(campus, db):
    call, ids, _ = campus
    rid = call("teacher1", "transfers", stay_id=ids["stay1"], room_id=ids["room2"], bed=2)["id"]
    call("admin", "moves", student_id=ids["student3"], room_id=ids["room2"], bed=2)
    call("deyu1", f"records/{rid}", 409, status="approved")
    assert db.get(DormRecord, rid).status == "pending"
    assert db.get(DormStay, ids["stay1"]).ended_at is None
    call("admin", "moves", student_id=ids["student1"], stay_id=ids["stay1"])
    call("deyu1", f"records/{rid}", 403, status="approved")


def test_enroll_with_bed(campus, db, client, auth):
    call, ids, _ = campus
    cls = db.query(Class).one()
    cls.name = "高三1班"
    incoming = db.get(User, ids["student3"])
    incoming.residence_type, incoming.dorm_number = "boarding", "预登记"
    db.commit()
    assert client.get("/api/users?keyword=student3", headers=auth("teacher1")).json()[0]["needs_enrollment_dorm"]
    url = f"/api/classes/{cls.id}/students"
    info = dict(residence_type="boarding", dorm_number="错误输入", room_id=ids["room1"], bed=2)
    data = dict(student_ids=[ids["student3"]], residences={ids["student3"]: info})
    res = client.post(url, headers=auth("teacher1"), json=data)
    assert res.status_code == 200, res.text
    assert db.get(User, ids["student3"]).dorm_number == "1号楼 101"
    data = dict(name="新学生", seat_number=7, **info)
    res = client.post(url + "/create", headers=auth("teacher1"), json=data)
    assert res.status_code == 409, res.text
    assert not db.query(User).filter_by(name="新学生").first()
    data["room_id"] = ids["room2"]
    res = client.post(url + "/create", headers=auth("teacher1"), json=data)
    assert res.status_code == 200, res.text
    sid = res.json()["id"]
    assert db.query(DormStay).filter_by(student_id=sid).one().bed == 2
