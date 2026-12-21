from datetime import datetime, timedelta

from app.core.security import hash_password
from app.models.class_ import Class, ClassTeacher
from app.models.period_time import PeriodTime
from app.models.user import User
from app.services.class_transfer_service import SCHOOL_TZ


def _user(username, stage="", role="subject_teacher"):
    return User(username=username, password_hash=hash_password("test123456"), name=username,
                role=role, supervisor_stage=stage)


def test_supervisors_schedule_only_their_stage_and_keep_personal_courses(client, auth, seed_users, db):
    junior, senior = _user("junior", "初中"), _user("senior", "高中")
    lower = Class(name="初三班", grade="初三", education_stage="初中", teacher_id=seed_users["teacher1"])
    upper = Class(name="高三班", grade="高三", education_stage="高中", teacher_id=seed_users["teacher2"])
    db.add_all([junior, senior, lower, upper])
    db.flush()
    db.add(ClassTeacher(class_id=upper.id, teacher_id=junior.id, subject="物理"))
    db.commit()
    a, b = auth("junior"), auth("senior")
    path = "/api/timetables"
    for headers, cls in [(a, lower), (b, upper)]:
        options = client.get(path + "/options", headers=headers).json()
        assert [row["id"] for row in options["classes"]] == [cls.id]
        assert {t["id"] for t in options["teachers"]} == set(options["classes"][0]["teacher_ids"])
        assert all("username" not in t for t in options["teachers"])
        assert client.get("/api/lesson-observations", headers=headers).json() == []
        assert client.put("/api/period-times/1", headers=headers,
                          json={"start_time": "09:00", "end_time": "09:45"}).status_code == 403
    one = dict(class_id=lower.id, teacher_id=lower.teacher_id, subject=" 班会 ", weekday=1, period=1)
    two = dict(one, class_id=upper.id, teacher_id=junior.id, subject="物理")
    assert client.post(path, headers=a, json=two).status_code == 403
    assert client.post(path, headers=b, json=one).status_code == 403
    assert client.post(path, headers=a, json=dict(one, teacher_id=upper.teacher_id)).status_code == 422
    first = client.post(path, headers=a, json=one).json()
    second = client.post(path, headers=b, json=two).json()
    assert first["subject"] == "班会"
    assert client.post(path, headers=b, json=two).status_code == 409
    assert client.get(path, headers=a).json() == [first]
    assert client.get(path, headers=b).json() == [second]
    assert client.get(path + "/mine", headers=a).json() == [second]
    assert client.get(path, headers=a, params={"class_id": upper.id}).json() == []
    assert len(client.get(path, headers=auth("admin")).json()) == 2
    url = f"{path}/{first['id']}"
    assert client.put(url, headers=b, json=two).status_code == 403
    assert client.put(url, headers=a, json=two).status_code == 403
    assert client.delete(url, headers=b).status_code == 403
    assert client.put(url, headers=a, json={"period": 2}).json()["period"] == 2
    assert client.delete(url, headers=a).status_code == 200
    junior.supervisor_stage = ""
    db.commit()
    assert client.post(path, headers=a, json=one).status_code == 403
    assert client.get(path + "/options", headers=a).status_code == 403
    assert client.get(path, headers=a).json() == [second]


def test_observations_by_occurrence_private_history_and_cancellation(client, auth, db, seed_users):
    cls = Class(name="测试班", grade="高三", teacher_id=seed_users["teacher1"])
    db.add_all([cls, _user("second", role="admin"), _user("lead", "初中"),
                PeriodTime(period=1, start_time="08:00", end_time="08:45")])
    db.commit()
    owner = auth("admin")
    today = datetime.now(SCHOOL_TZ).date()
    course = dict(class_id=cls.id, teacher_id=cls.teacher_id, subject="语文",
                  weekday=today.isoweekday(), period=1, classroom="301")
    entry = client.post("/api/timetables", headers=owner, json=course).json()
    path = "/api/lesson-observations"
    body = dict(entry_id=entry["id"], lesson_date=today.isoformat())
    evaluation = dict(comment="  课堂提问有层次  ", rating=4)
    assert client.post(path, headers=owner, json=dict(body, lesson_date=str(today + timedelta(days=1)))).status_code == 422
    item = client.post(path, headers=owner, json=body).json()
    assert item["start_time"] == "08:00" and item["classroom"] == "301"
    url = f"{path}/{item['id']}"
    for name in ["teacher1", "deyu1", "lead", "parent1"]:
        headers = auth(name)
        response = client.get(path, headers=headers)
        if name in ("teacher1", "lead"):
            assert response.json() == []
        else:
            assert response.status_code == 403
        assert client.post(path, headers=headers, json=body).status_code == 403
        assert client.put(url, headers=headers, json=evaluation).status_code == 403
        assert client.delete(url, headers=headers).status_code == 403
    other = auth("second")
    assert client.get(path, headers=other).json() == []
    assert client.put(url, headers=other, json=evaluation).status_code == 404
    assert client.delete(url, headers=other).status_code == 404
    future = client.post(path, headers=owner, json=dict(body, lesson_date=str(today + timedelta(days=7)))).json()
    future_url = f"{path}/{future['id']}"
    assert client.put(future_url, headers=owner, json=evaluation).status_code == 422
    assert client.delete(future_url, headers=owner).status_code == 200
    for invalid in [dict(comment=" "), dict(evaluation, rating=6), dict(comment="字" * 2001)]:
        assert client.put(url, headers=owner, json=invalid).status_code == 422
    saved = client.put(url, headers=owner, json=evaluation).json()
    assert saved["comment"] == evaluation["comment"].strip() and saved["rating"] == 4
    assert client.post(path, headers=owner, json=body).json() == saved
    assert client.put(url, headers=owner, json={"comment": "补充建议"}).status_code == 200
    assert client.delete(url, headers=owner).status_code == 409
    entry_url = f"/api/timetables/{entry['id']}"
    assert client.put(entry_url, headers=owner, json={"subject": "数学"}).status_code == 200
    assert client.delete(entry_url, headers=owner).status_code == 200
    history, = client.get(path, headers=owner).json()
    assert history["entry_id"] is None and history["subject"] == "语文" and history["comment"] == "补充建议"
    assert history["can_edit"] is True
    assert client.get(path, headers=auth("teacher1")).json() == [dict(history, can_edit=False)]


def test_shared_evaluations_are_read_only_and_follow_original_lesson(client, auth, db, seed_users):
    teacher = _user("subject")
    lead = _user("senior", "高中")
    cls = Class(name="高中一班", grade="高三", education_stage="高中", teacher_id=seed_users["teacher1"])
    db.add_all([teacher, lead, cls, _user("junior", "初中"), _user("peer", role="admin")])
    db.flush()
    db.add(ClassTeacher(class_id=cls.id, teacher_id=teacher.id, subject="数学"))
    db.commit()
    owner, peer, senior, junior, subject, head = map(auth, ["admin", "peer", "senior", "junior", "subject", "teacher1"])
    today = datetime.now(SCHOOL_TZ).date()
    course = dict(class_id=cls.id, teacher_id=teacher.id, subject="数学", weekday=today.isoweekday(), period=1)
    entry = client.post("/api/timetables", headers=owner, json=course).json()
    path = "/api/lesson-observations"
    item = client.post(path, headers=owner, json=dict(entry_id=entry["id"], lesson_date=str(today))).json()
    url = f"{path}/{item['id']}"
    for reader in [peer, senior, subject]:
        assert client.get(path, headers=reader).json() == []
    saved = client.put(url, headers=owner, json={"rating": 5, "comment": "课堂互动充分"}).json()
    assert saved["can_edit"] and saved["observer_name"] == "管理员"
    for reader in [peer, senior, subject]:
        assert client.get(path, headers=reader).json() == [dict(saved, can_edit=False)]
        assert client.put(url, headers=reader, json={"comment": "改写"}).status_code in (403, 404)
        assert client.delete(url, headers=reader).status_code in (403, 404)
    assert client.get(path, headers=owner).json() == [saved]
    assert client.get(path, headers=junior).json() == []
    assert client.get(path, headers=head).json() == []
    assert client.put(f"/api/timetables/{entry['id']}", headers=owner, json={"teacher_id": cls.teacher_id}).status_code == 200
    lead.supervisor_stage = ""
    db.commit()
    assert client.get(path, headers=senior).json() == []
    assert client.get(path, headers=head).json() == []
    assert client.get(path, headers=subject).json() == [dict(saved, can_edit=False)]
