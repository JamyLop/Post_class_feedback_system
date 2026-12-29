"""住宿工作台。班级、家庭、身份和审计沿用一生一案。"""

from collections import defaultdict
from datetime import date, timedelta
from typing import Annotated, Literal, get_args

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import require_roles
from app.core.database import get_db
from app.models.class_ import Class, ClassStudent
from app.models.dormitory import (
    DormBuilding as Building,
)
from app.models.dormitory import (
    DormRecord as Record,
)
from app.models.dormitory import (
    DormRoom as Room,
)
from app.models.dormitory import (
    DormStay as Stay,
)
from app.models.student_case import CaseStudentProfile, StudentCase
from app.models.user import (
    ROLE_ADMIN,
    ROLE_DEYU_DIRECTOR,
    ROLE_DORM,
    ROLE_PARENT,
    ROLE_STUDENT,
    ROLE_TEACHER,
    USER_STATUS_ACTIVE,
    User,
)
from app.services.class_transfer_service import SCHOOL_TZ, current_head_student_ids
from app.services.monthly_sms_schedule import school_now
from app.services.student_case_service import audit, family_student_ids

router = APIRouter(prefix="/dormitory", tags=["住宿管理"])
# 仅在宿舍模块内共用管理权限。操作和审计仍使用本人身份。
DORM_ADMIN_ROLES = [ROLE_ADMIN, ROLE_DEYU_DIRECTOR]
DORM_OPERATOR_ROLES = [*DORM_ADMIN_ROLES, ROLE_DORM]
DORM_STAFF_ROLES = [*DORM_OPERATOR_ROLES, ROLE_TEACHER]
Database = Annotated[Session, Depends(get_db)]
families = (ROLE_STUDENT, ROLE_PARENT)
DormAdmin = Annotated[User, Depends(require_roles(DORM_ADMIN_ROLES))]
Operator = Annotated[User, Depends(require_roles(DORM_OPERATOR_ROLES))]
Viewer = Annotated[User, Depends(require_roles([*DORM_STAFF_ROLES, *families]))]
HistoryViewer = Annotated[User, Depends(require_roles(DORM_STAFF_ROLES))]


class Form(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")


class BuildingForm(Form):
    name: str = Field(min_length=1, max_length=16)
    manager_id: int | None = None


class RoomForm(Form):
    building_id: int
    number: str = Field(min_length=1, max_length=12)
    capacity: int = Field(ge=1, le=50)


class Move(Form):
    student_id: int
    # 原入住记录是并发校验条件。空值只能首次入住，不能覆盖他人刚完成的调整。
    stay_id: int | None = None
    room_id: int | None = None
    bed: int | None = Field(None, ge=1)


RecordKind = Literal["evening", "leave", "hygiene", "discipline"]


class Entry(Form):
    kind: RecordKind
    stay_id: int | None = None
    room_id: int | None = None
    day: date
    through: date | None = None
    status: str = ""
    note: str = Field("", max_length=300)


class RoomCheck(Form):
    room_id: int
    day: date
    kind: Literal["evening"]
    stay_ids: list[int] = Field(min_length=1, max_length=50)


CheckStatus = Literal["present", "on_leave", "late", "absent"]


class Correction(Form):
    previous: CheckStatus
    status: CheckStatus
    note: str = Field("", max_length=300)


class Handle(Form):
    status: Literal["approved", "rejected", "done", "cancelled"]
    reply: str = Field("", max_length=300)


def require(ok, message="无权限访问", code=403):
    if not ok:
        raise HTTPException(code, message)


def save(db, user, obj, action, detail=None):
    try:
        db.add(obj)
        db.flush()
        audit(db, user.id, "dorm." + action, obj.__tablename__, obj.id, detail=detail)
        db.commit()
        return {"id": obj.id}
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "记录重复或床位已被占用，请刷新后重试") from exc


def validate_manager(db, manager_id):
    if manager_id is not None:
        require(
            db.query(User.id).filter_by(id=manager_id, role=ROLE_DORM, status=USER_STATUS_ACTIVE).first(),
            "请选择有效宿管老师",
            422,
        )


@router.post("/buildings")
def add_building(body: BuildingForm, db: Database, user: DormAdmin):
    validate_manager(db, body.manager_id)
    return save(db, user, Building(**body.model_dump()), "building")


@router.put("/buildings/{building_id}")
def update_building(building_id: int, body: BuildingForm, db: Database, user: DormAdmin):
    building = db.get(Building, building_id, with_for_update=True)
    require(building, "楼栋不存在", 404)
    validate_manager(db, body.manager_id)
    require(building.name == body.name, "楼栋名称已变化，请刷新", 409)
    building.manager_id = body.manager_id
    return save(db, user, building, "manager", {"manager_id": body.manager_id})


@router.post("/rooms")
def add_room(body: RoomForm, db: Database, user: DormAdmin):
    require(db.get(Building, body.building_id), "请选择楼栋", 422)
    return save(db, user, Room(**body.model_dump()), "room")


@router.post("/moves")
def move(body: Move, db: Database, user: Operator):
    # 宿管只对已在管辖范围内的在住学生调寝或退宿，不开放全校学籍检索。
    if user.role == ROLE_DORM:
        require(
            db.query(Stay)
            .filter(
                Stay.id == body.stay_id,
                Stay.student_id == body.student_id,
                Stay.ended_at.is_(None),
                Stay.room_id.in_(rooms_for(db, user).with_entities(Room.id)),
            )
            .first()
        )
    student = db.query(User).filter_by(id=body.student_id, role=ROLE_STUDENT).with_for_update().first()
    require(student, "学籍不存在", 404)
    old = db.query(Stay).filter_by(student_id=student.id, ended_at=None).with_for_update().first()
    require((old.id if old else None) == body.stay_id, "住宿信息有变化，请刷新后重试", 409)
    if user.role == ROLE_DORM:
        managed = {
            r.id
            for r in rooms_for(db, user)
            .filter(Room.id.in_([old.room_id, body.room_id]))
            .order_by(Room.id)
            .with_for_update()
        }
        require(old.room_id in managed and (body.room_id is None or body.room_id in managed))
    now = school_now()
    if old:
        old.ended_at = now
        db.flush()
    if body.room_id is not None:
        room = db.get(Room, body.room_id)
        require(room and body.bed in room.student_beds(), "床位无效", 422)
        require(student.status == USER_STATUS_ACTIVE, "账号已停用", 422)
        require(not old or (room.id, body.bed) != (old.room_id, old.bed), "请选择新床位", 422)
        obj = Stay(student_id=student.id, room_id=room.id, bed=body.bed,
                   roster_class=old.roster_class if old else None)
        student.residence_type = "boarding"
        student.dorm_number = f"{db.get(Building, room.building_id).name} {room.number}"
    else:
        require(old and not body.bed, "没有可退的床位", 422)
        obj = old
        student.residence_type = None
        student.dorm_number = ""
        # 退宿后原假条不再对下一次入住生效。
        db.query(Record).filter(
            Record.stay_id.in_(db.query(Stay.id).filter_by(student_id=student.id)),
            Record.kind == "leave",
            Record.through >= now.date(),
            Record.status.in_(["pending", "approved"]),
        ).update({"status": "cancelled", "handler_id": user.id}, synchronize_session=False)
    # 同步各期档案的当前宿舍展示字段，已保存的历史版本快照不回写。
    db.query(CaseStudentProfile).filter(
        CaseStudentProfile.student_case_id.in_(db.query(StudentCase.id).filter_by(student_id=student.id))
    ).update({"dorm_number": student.dorm_number}, synchronize_session=False)
    return save(db, user, obj, "move" if body.room_id else "checkout", {"from": body.stay_id})


def rooms_for(db, user):
    q = db.query(Room).join(Building)
    return q.filter(Building.manager_id == user.id) if user.role == ROLE_DORM else q


def student_scope(db, user):
    if user.role == ROLE_TEACHER:
        return current_head_student_ids(db, user)
    if user.role in families:
        return family_student_ids(db, user)
    if user.role == ROLE_DORM:
        return db.query(Stay.student_id).filter(
            Stay.room_id.in_(rooms_for(db, user).with_entities(Room.id)), Stay.ended_at.is_(None)
        )
    return None


def scoped_records(db, user):
    # 读写共用当前事项类型，已下线的历史记录不进入待办、月度统计或处理接口。
    q = (
        db.query(Record, Stay.student_id)
        .outerjoin(Stay, Record.stay_id == Stay.id)
        .filter(Record.kind.in_(get_args(RecordKind)))
    )
    if user.role == ROLE_DORM:
        return q.filter(Record.room_id.in_(rooms_for(db, user).with_entities(Room.id)))
    if user.role == ROLE_PARENT:
        return q.filter(False)
    if user.role in (ROLE_TEACHER, ROLE_STUDENT):
        q = q.filter(Stay.student_id.in_(student_scope(db, user)))
        if user.role == ROLE_STUDENT:
            q = q.filter(Record.kind == "leave", Record.actor_id == user.id)
    return q


def allowed_actions(user, row):
    if row.status not in ("pending", "absent", "late", "failed"):
        return []
    if row.kind == "leave":
        if user.role in DORM_ADMIN_ROLES or user.role == ROLE_TEACHER:
            return ["approved", "rejected"]
        if user.role == ROLE_STUDENT:
            return ["cancelled"]
    elif row.kind == "hygiene" and user.role in DORM_OPERATOR_ROLES:
        return ["done"]
    elif row.kind in ("evening", "discipline") and user.role in DORM_STAFF_ROLES:
        if not row.reply:
            return ["done"]
    return []


def approved_ids(db, ids, day):
    return {
        sid
        for (sid,) in db.query(Stay.student_id)
        .join(Record, Record.stay_id == Stay.id)
        .filter(
            Stay.student_id.in_(ids),
            Record.kind == "leave",
            Record.status == "approved",
            Record.day <= day,
            Record.through >= day,
        )
    }


@router.post("/room-checks")
def room_checks(body: RoomCheck, db: Database, user: Operator):
    require(body.day == school_now().date(), "仅可查今天的寝室", 422)
    # 只处理确认名单中的入住编号。提交前调入者不自动登记，已查或准假者不覆盖。
    stays = (
        db.query(Stay)
        .filter(Stay.room_id == body.room_id, Stay.ended_at.is_(None), Stay.id.in_(body.stay_ids))
        .order_by(Stay.id)
        .with_for_update()
        .all()
    )
    require(rooms_for(db, user).filter(Room.id == body.room_id).with_for_update().first())
    require(len(stays) == len(body.stay_ids), "入住名单已变更，请刷新后核对", 409)
    checked = {
        sid
        for (sid,) in db.query(Record.stay_id).filter_by(room_id=body.room_id, day=body.day, kind=body.kind)
    }
    excused = approved_ids(db, [s.student_id for s in stays], body.day)
    ids = [s.id for s in stays if s.id not in checked and s.student_id not in excused]
    for sid in ids:
        db.add(
            Record(
                stay_id=sid,
                room_id=body.room_id,
                actor_id=user.id,
                kind=body.kind,
                day=body.day,
                status="present",
            )
        )
    audit(
        db,
        user.id,
        "dorm.room_check",
        "dorm_rooms",
        body.room_id,
        detail={"stay_ids": ids, "kind": body.kind},
    )
    db.commit()
    return {"count": len(ids)}


@router.put("/checks/{record_id}")
def correct_check(record_id: int, body: Correction, db: Database, user: Operator):
    result = scoped_records(db, user).filter(Record.id == record_id).with_for_update(of=Record).first()
    require(result)
    row, sid = result
    require(row.kind == "evening" and row.day == school_now().date(), "仅可更正当日查寝", 422)
    require(
        row.status == body.previous and not approved_ids(db, [sid], row.day), "查寝状态已更新，请刷新", 409
    )
    require(row.status != body.status, "请选择不同的查寝结果", 422)
    # 首页只切换本次查寝结果，不生成假条。历史异常仍需填写更正原因。
    if {row.status, body.status} == {"present", "on_leave"}:
        require(db.query(Stay).filter_by(id=row.stay_id, ended_at=None).first(), "住宿已变更，请刷新", 409)
    else:
        require(body.note, "请填写更正原因", 422)
    before = {"status": row.status, "note": row.note, "reply": row.reply, "handler_id": row.handler_id}
    row.status, row.note, row.reply, row.handler_id = body.status, body.note, "", None
    return save(db, user, row, "correct", before)


@router.post("/records")
def record(body: Entry, db: Database, user: Viewer):
    today = school_now().date()
    kind = body.kind
    require(
        user.role in DORM_OPERATOR_ROLES
        or (user.role in (ROLE_STUDENT, ROLE_TEACHER) and kind == "leave")
    )
    require(body.day == today or kind == "leave", "只能登记今天的情况，请刷新", 422)
    values = body.model_dump()
    if kind == "hygiene":
        require(
            body.room_id and not body.stay_id and body.status in ("passed", "failed"),
            "请选择房间和检查结果",
            422,
        )
    else:
        stay = db.query(Stay).filter_by(id=body.stay_id, ended_at=None)
        scope = student_scope(db, user)
        if scope is not None:
            stay = stay.filter(Stay.student_id.in_(scope))
        stay = stay.with_for_update().first()
        require(stay, "无权操作或住宿已变更")
        values["room_id"] = stay.room_id
        if kind == "evening":
            require(body.status in ("present", "on_leave", "late", "absent"), "查寝状态无效", 422)
            require(not approved_ids(db, [stay.student_id], today), "已批准住宿请假，请刷新", 409)
        else:
            require(body.note, "请填写事由", 422)
            values["status"] = "pending"
    require(rooms_for(db, user).filter(Room.id == values["room_id"]).with_for_update().first())
    if kind == "leave":
        require(body.through and today <= body.day <= body.through, "请检查请假起止日期", 422)
        conflict = (
            db.query(Record)
            .join(Stay)
            .filter(
                Stay.student_id == stay.student_id,
                Record.kind == kind,
                Record.status.in_(["pending", "approved"]),
                Record.day <= body.through,
                Record.through >= body.day,
            )
            .first()
        )
        require(not conflict, "该时段已有申请或已准假", 409)
    else:
        values["through"] = None
    return save(db, user, Record(**values, actor_id=user.id), kind)


@router.put("/records/{record_id}")
def handle(record_id: int, body: Handle, db: Database, user: Viewer):
    result = scoped_records(db, user).filter(Record.id == record_id).with_for_update(of=Record).first()
    require(result)
    row, _sid = result
    require(body.status in allowed_actions(user, row), "无权处理或记录已更新")
    require(body.reply or body.status not in ("rejected", "done"), "请填写处理结果", 422)
    if row.kind == "evening":
        # 跟进不抹掉迟归、缺寝事实，评定按原记录统计。
        row.reply = body.reply
    else:
        row.status, row.reply = body.status, body.reply
    row.handler_id = user.id
    return save(db, user, row, "handle", {"status": body.status})


def scoped_stays(db, user):
    stays = (
        db.query(Stay, Room, Building)
        .join(Room, Room.id == Stay.room_id)
        .join(Building, Building.id == Room.building_id)
    )
    if user.role == ROLE_DORM:
        return stays.filter(Building.manager_id == user.id)
    scope = student_scope(db, user)
    return stays.filter(Stay.student_id.in_(scope)) if scope is not None else stays


@router.get("/students/{student_id}/night-history")
def night_history(student_id: int, start: date, end: date, db: Database, user: HistoryViewer):
    require(start <= end <= school_now().date(), "请检查起止日期，不能晚于今天", 422)
    require((end - start).days < 366, "一次最多查看 366 天", 422)
    stays = scoped_stays(db, user).filter(Stay.student_id == student_id).all()
    require(stays, "无权查看或没有入住记录")

    locations, nights = {}, {}
    for stay, room, building in stays:
        locations[stay.id] = f"{building.name} {room.number} · {stay.bed}床"
        # 以学校日期的当晚床位补齐未查。退宿当天不补，调寝时也不为旧床位重复补记。
        first = max(start, stay.created_at.astimezone(SCHOOL_TZ).date())
        stop = end + timedelta(days=1)
        if stay.ended_at:
            stop = min(stop, stay.ended_at.astimezone(SCHOOL_TZ).date())
        for offset in range((stop - first).days):
            nights[first + timedelta(days=offset)] = stay.id

    rows = []
    # 按当时的入住编号读取，包括退宿或调寝当天已登记的事实。
    for record, _ in scoped_records(db, user).filter(
        Record.stay_id.in_(locations.keys()), Record.kind == "evening", Record.day.between(start, end)
    ).order_by(Record.id.desc()):
        nights.pop(record.day, None)
        rows.append({"day": record.day, "location": locations[record.stay_id], "status": record.status})

    # 已准假可跟随学生调寝，只在可见床位的空白晚查上标记，不返回假条内容。
    excused = set()
    for day, through in (
        db.query(Record.day, Record.through)
        .join(Stay, Record.stay_id == Stay.id)
        .filter(Stay.student_id == student_id, Record.kind == "leave", Record.status == "approved",
                Record.day <= end, Record.through >= start)
    ):
        first = max(day, start)
        excused.update(first + timedelta(days=i) for i in range((min(through, end) - first).days + 1))
    for day, stay_id in nights.items():
        status = "excused" if day in excused else "unchecked"
        rows.append({"day": day, "location": locations[stay_id], "status": status})
    return {"rows": sorted(rows, key=lambda row: row["day"], reverse=True)}


@router.get("/overview")
def overview(
    db: Database,
    user: Viewer,
    day: date | None = None,
    student_id: int | None = None,
):
    now = school_now()
    today = now.date()
    day = day or today
    require(day.year < 9999, "日期超出有效范围", 422)
    first = day.replace(day=1)
    last = date(first.year + int(first.month == 12), first.month % 12 + 1, 1)
    family = user.role in families
    setup = user.role in DORM_ADMIN_ROLES and student_id is None
    operate = user.role in DORM_OPERATOR_ROLES and student_id is None
    stays = scoped_stays(db, user)
    if student_id is not None:
        stays = stays.filter(Stay.student_id == student_id)
    if family:
        stays = stays.filter(Stay.ended_at.is_(None))
    stays = stays.order_by(Stay.id.desc()).all()
    locations = {s.id: f"{b.name} {r.number} · {s.bed}床" for s, r, b in stays}
    active = {s.student_id: s for s, _, _ in stays if s.ended_at is None}
    # 班主任没有全楼房间目录，按已经过权限筛选的入住记录提供分组信息。
    room_info = {r.id: (b.name, r.number) for s, r, b in stays if s.ended_at is None}
    names = db.query(User.id, User.name, User.username, User.dorm_number, User.residence_type).filter(User.role == ROLE_STUDENT)
    if setup:
        names = names.filter(or_(User.status == USER_STATUS_ACTIVE, User.id.in_(active.keys())))
    else:
        names = names.filter(User.id.in_({s.student_id for s, _, _ in stays}))
    users = {u.id: u for u in names.order_by(User.name, User.id)}
    classes = defaultdict(list)
    if not family:
        for sid, name in (
            db.query(ClassStudent.student_id, Class.name)
            .join(Class, Class.id == ClassStudent.class_id)
            .filter(ClassStudent.student_id.in_(users.keys()))
        ):
            classes[sid].append(name)
    rooms = {}
    buildings, managers = [], []
    if operate:
        for r, b in rooms_for(db, user).add_entity(Building).order_by(Building.name, Room.number):
            rooms[r.id] = {
                "id": r.id,
                "name": f"{b.name} {r.number}",
                "capacity": r.capacity,
                "free": r.student_beds(),
            }
        for s in active.values():
            rooms[s.room_id]["free"].remove(s.bed)
    if setup:
        managers = [
            {"id": m.id, "name": m.name}
            for m in db.query(User).filter_by(role=ROLE_DORM, status=USER_STATUS_ACTIVE)
        ]
        buildings = [
            {"id": b.id, "name": b.name, "manager_id": b.manager_id}
            for b in db.query(Building).order_by(Building.name)
        ]
    # 日常在寝记录量最大，只返回所选日。当月异常、其他事项和跨月未结事项仍可查阅。
    q = scoped_records(db, user).filter(
        or_(Record.status.notin_(["present", "on_leave"]), Record.day == day),
        or_(
            (Record.day >= first) & (Record.day < last),
            (Record.day < last) & (Record.through >= first),
            Record.status.in_(["pending", "failed"]),
            Record.status.in_(["late", "absent"]) & (Record.reply == ""),
        ),
    )
    if student_id is not None:
        q = q.filter(Stay.student_id == student_id)
    stats, marks, records = defaultdict(lambda: defaultdict(int)), defaultdict(dict), []
    check_ids = defaultdict(dict)
    # 请假跟随学生跨楼调寝，宿管只需要知道当日是否已准假。
    if not family:
        for sid in approved_ids(db, list(active), day):
            marks[sid] = {"evening": "excused"}
    for row, sid in q.order_by(Record.id.desc()):
        if sid and sid not in users:
            continue
        if not family and first <= row.day < last and sid:
            if row.kind == "evening":
                stats[sid][row.status] += 1
                if row.day == day and row.stay_id == getattr(active.get(sid), "id", None):
                    if operate and marks[sid].get(row.kind) != "excused":
                        check_ids[sid][row.kind] = row.id
                    marks[sid][row.kind] = row.status
            else:
                stats[sid][row.kind] += 1
        if student_id is not None:
            continue
        actions = allowed_actions(user, row)
        records.append(
            {
                "id": row.id,
                "kind": row.kind,
                "day": row.day,
                "through": row.through,
                "status": row.status,
                "note": "" if row.kind == "leave" and user.role == ROLE_DORM else row.note,
                "reply": "" if row.kind == "leave" and user.role == ROLE_DORM else row.reply,
                "student_id": sid,
                "name": users[sid].name if sid else "",
                "room_id": row.room_id,
                "location": locations.get(row.stay_id) or rooms.get(row.room_id, {}).get("name", ""),
                "actions": actions,
            }
        )
    students = []
    for sid, u in users.items():
        stay = active.get(sid)
        if not stay and not family and not setup and student_id is None:
            continue
        students.append(
            {
                "id": sid,
                "name": u.name,
                "classes": "、".join(classes[sid]) or (
                    stay.roster_class if not family and stay and stay.roster_class else ""
                ),
                "number": u.username if setup else "",
                "legacy": u.dorm_number if setup and not stay else "",
                "residence_type": u.residence_type if setup else None,
                "stay_id": stay.id if stay else None,
                "room_id": stay.room_id if stay else None,
                "building_name": room_info[stay.room_id][0] if stay else "",
                "room_number": room_info[stay.room_id][1] if stay else "",
                "bed": stay.bed if stay else None,
                "location": locations[stay.id] if stay else "",
                "marks": marks[sid],
                "check_ids": check_ids[sid],
                "stats": stats[sid],
            }
        )
    history = (
        []
        if family or student_id is not None
        else [
            {
                "id": s.id,
                "student_id": s.student_id,
                "name": users[s.student_id].name,
                "location": locations[s.id],
                "start": s.created_at.astimezone(SCHOOL_TZ).date(),
                "end": s.ended_at.astimezone(SCHOOL_TZ).date() if s.ended_at else None,
                "room_id": s.room_id,
            }
            for s, _, _ in stays
        ]
    )
    return {
        "today": today,
        "shift": "evening",
        "day": day,
        "setup": setup,
        "operate": operate,
        "family": family,
        "request": user.role in DORM_STAFF_ROLES or user.role == ROLE_STUDENT,
        "students": students,
        "rooms": list(rooms.values()),
        "buildings": buildings,
        "managers": managers,
        "records": records,
        "history": history,
    }
