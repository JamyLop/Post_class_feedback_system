"""住宿工作台。班级、家庭、身份和审计沿用一生一案。"""

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal, get_args
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import require_roles
from app.core.database import get_db
from app.models.class_ import Class, ClassStudent, ClassTeacher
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
from app.services.dorm_beds import available_rooms, check_target, sync_profiles
from app.models.user import (
    ROLE_ADMIN,
    ROLE_CONSULTANT,
    ROLE_DEYU_DIRECTOR,
    ROLE_DORM,
    ROLE_LABELS,
    ROLE_PARENT,
    ROLE_STUDENT,
    ROLE_SUBJECT_TEACHER,
    ROLE_TEACHER,
    USER_STATUS_ACTIVE,
    User,
)
from app.services.class_transfer_service import SCHOOL_TZ, current_head_student_ids, roster_at
from app.services.monthly_sms_schedule import school_now
from app.services.student_case_service import audit, family_student_ids

router = APIRouter(prefix="/dormitory", tags=["住宿管理"])
# 仅在宿舍模块内共用管理权限。操作和审计仍使用本人身份。
DORM_ADMIN_ROLES = [ROLE_ADMIN, ROLE_DEYU_DIRECTOR]
DORM_OPERATOR_ROLES = [*DORM_ADMIN_ROLES, ROLE_DORM]
DORM_STAFF_ROLES = [*DORM_OPERATOR_ROLES, ROLE_TEACHER]
RESIDENT_STAFF_ROLES = [*DORM_STAFF_ROLES, ROLE_CONSULTANT, ROLE_SUBJECT_TEACHER]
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
    # 旧版客户端仍会提交床位数字符串。
    capacity: int = Field(default=4, ge=4, le=4)


class Move(Form):
    student_id: int
    # 原入住记录是并发校验条件。空值只能首次入住，不能覆盖他人刚完成的调整。
    stay_id: int | None = None
    room_id: int | None = None
    bed: int | None = Field(None, ge=1)


class StaffTarget(Form):
    room_id: int
    bed: int = Field(ge=1, le=4)


class StaffSource(Form):
    source_room_id: int
    source_bed: int = Field(ge=1, le=4)
    previous: str = Field(min_length=1, max_length=160)


class StaffAssign(StaffTarget):
    action: Literal["assign"]
    staff_id: int


class StaffBind(StaffSource):
    action: Literal["bind"]
    staff_id: int


class StaffMove(StaffSource, StaffTarget):
    action: Literal["move"]


class StaffCheckout(StaffSource):
    action: Literal["checkout"]


class Transfer(Form):
    stay_id: int
    room_id: int
    bed: int = Field(ge=1)
    note: str = Field("", max_length=300)


CheckKind = Literal["noon", "evening"]
CHECK_KINDS = get_args(CheckKind)
RecordKind = Literal[CheckKind, "leave", "hygiene", "discipline"]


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
    kind: CheckKind
    stay_ids: list[int] = Field(min_length=1, max_length=50)


CheckStatus = Literal["present", "on_leave", "late", "absent"]


class Correction(Form):
    previous: CheckStatus
    status: CheckStatus
    note: str = Field("", max_length=300)


class Handle(Form):
    status: Literal["approved", "rejected", "done", "cancelled", "explain"]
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
def move(body: Move, db: Database, user: HistoryViewer):
    if user.role == ROLE_TEACHER:
        require(body.stay_id is None and body.room_id and body.bed, "班主任仅可直接分床，调宿请提交申请")
        require(db.query(User.id).filter(
            User.id == body.student_id, User.id.in_(student_scope(db, user))
        ).with_for_update().first())
    return apply_move(body, db, user)


def apply_move(body, db, user, approval=None):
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
        # 同一入住一旦结束，旧申请不能被重复批准或用于另一张床。
        pending = db.query(Record).filter_by(kind="transfer", stay_id=old.id, status="pending")
        if approval:
            pending = pending.filter(Record.id != approval.id)
        pending.update({"status": "cancelled", "handler_id": user.id}, synchronize_session=False)
        old.ended_at = now
        db.flush()
    if body.room_id is not None:
        room = check_target(db, body.room_id, body.bed)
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
    sync_profiles(db, student)
    detail = {"from": body.stay_id}
    if approval:
        audit(db, user.id, "dorm.handle", approval.__tablename__, approval.id, detail={"status": "approved"})
        detail["application"] = approval.id
    return save(db, user, obj, "move" if body.room_id else "checkout", detail)


@router.get("/free-beds")
def free_beds(db: Database, user: Annotated[User, Depends(require_roles([ROLE_TEACHER]))]):
    return available_rooms(db)


@router.post("/transfers")
def request_transfer(body: Transfer, db: Database, user: Annotated[User, Depends(require_roles([ROLE_TEACHER]))]):
    stay = db.query(Stay).filter(
        Stay.id == body.stay_id, Stay.student_id.in_(student_scope(db, user)), Stay.ended_at.is_(None)
    ).with_for_update().first()
    require(stay, "仅可为所带在住学生申请调宿")
    require(not db.query(Record.id).filter_by(kind="transfer", stay_id=stay.id, status="pending").first(),
            "已有待审批调宿申请", 409)
    check_target(db, body.room_id, body.bed)
    row = Record(**body.model_dump(exclude={"bed"}), target_bed=body.bed, actor_id=user.id, kind="transfer", status="pending",
                 day=school_now().date())
    return save(db, user, row, "transfer")


def rooms_for(db, user):
    q = db.query(Room).join(Building)
    return q.filter(Building.manager_id == user.id) if user.role == ROLE_DORM else q


def staff_directory(db):
    return db.query(User).filter(User.role.in_(RESIDENT_STAFF_ROLES), User.status == USER_STATUS_ACTIVE)


def assigned_staff(db):
    for (beds,) in db.query(Room.staff_beds).filter(Room.staff_beds.isnot(None)):
        # 旧数据中既有 SQL NULL 也有 JSON null。
        for entry in (beds or {}).values():
            if isinstance(entry, dict) and entry.get("staff_id"):
                yield entry["staff_id"]


@router.get("/staff-options")
def staff_options(db: Database, user: Operator):
    require(rooms_for(db, user).first(), "暂无可管理的宿舍")
    # 只在分床时读取姓名与角色，不返回手机号、学籍或其他楼栋的床号。
    assigned = set(assigned_staff(db))
    return [
        {"id": u.id, "name": u.name, "role": ROLE_LABELS[u.role]}
        for u in staff_directory(db).with_entities(User.id, User.name, User.role).order_by(User.name, User.id)
        if u.id not in assigned
    ]


@router.post("/staff-beds")
def change_staff_bed(body: StaffAssign | StaffMove | StaffCheckout | StaffBind, db: Database, user: Operator):
    source = isinstance(body, StaffSource)
    target = isinstance(body, StaffTarget)
    room_ids = set()
    if source:
        room_ids.add(body.source_room_id)
    if target:
        room_ids.add(body.room_id)
    # 同一账号在不同楼栋同时分床时先串行校验账号，再以固定顺序锁定房间。
    staff = None
    if isinstance(body, (StaffAssign, StaffBind)):
        staff = staff_directory(db).filter(User.id == body.staff_id).with_for_update().first()
        require(staff, "请选择有效的教职工账号", 422)
    rooms = {
        r.id: r for r in rooms_for(db, user).filter(Room.id.in_(room_ids)).order_by(Room.id).with_for_update()
    }
    require(set(rooms) == room_ids, "房间不在管理范围内")
    old = None
    if source:
        origin = rooms[body.source_room_id]
        old = next((s for s in origin.staff_slots() if s["bed"] == body.source_bed), None)
        require(old and old["ref"] == body.previous, "教职工床位已变化，请刷新后重试", 409)
        if isinstance(body, StaffBind):
            require(not old["staff_id"], "该床位已关联账号", 409)
    if staff:
        require(staff.id not in assigned_staff(db), "该教职工已有床位，请使用调寝", 409)
    if target:
        # 学生分床、入班分床、调宿审批均使用同一房间锁和在住检查。
        dest = rooms[body.room_id]
        require(str(body.bed) not in (dest.staff_beds or {}), "该床位已有教职工入住", 409)
        check_target(db, dest.id, body.bed)
    if source and not isinstance(body, StaffBind):
        remaining = dict(origin.staff_beds)
        del remaining[str(body.source_bed)]
        origin.staff_beds = remaining or None
        # 早期导入还会把教职工床号从开放名单扣除，只释放本次腾出的那一床。
        if origin.bed_numbers is not None and body.source_bed not in origin.bed_numbers:
            origin.bed_numbers = sorted([*origin.bed_numbers, body.source_bed])
    if isinstance(body, StaffBind):
        dest = origin
    if not isinstance(body, StaffCheckout):
        bed = body.bed if target else body.source_bed
        entry = {
            "name": staff.name if staff else old["name"],
            "staff_id": staff.id if staff else old["staff_id"],
            "ref": uuid4().hex,
        }
        dest.staff_beds = {**(dest.staff_beds or {}), str(bed): entry}
    # 教职工只占房间床位，不写学生入住、考勤、档案或请假记录。
    detail = body.model_dump(exclude={"previous"})
    if old:
        detail["previous_staff"] = old["name"]
        detail["previous_staff_id"] = old["staff_id"]
    return save(db, user, dest if target else origin, "staff." + body.action, detail)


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
        .filter(Record.kind.in_((*get_args(RecordKind), "transfer")))
    )
    if user.role == ROLE_DORM:
        return q.filter(Record.kind != "transfer", Record.room_id.in_(rooms_for(db, user).with_entities(Room.id)))
    if user.role == ROLE_PARENT:
        return q.filter(False)
    if user.role in (ROLE_TEACHER, ROLE_STUDENT):
        q = q.filter(Stay.student_id.in_(student_scope(db, user)))
        if user.role == ROLE_STUDENT:
            q = q.filter(Record.kind == "leave", Record.actor_id == user.id)
    return q


def allowed_actions(user, row):
    if row.kind == "transfer" and row.status == "pending":
        return ["approved", "rejected"] if user.role == ROLE_DEYU_DIRECTOR else []
    if row.kind in CHECK_KINDS and row.status == "on_leave" and row.leave_reason == "":
        return ["explain"] if user.role == ROLE_TEACHER else []
    if row.status not in ("pending", "absent", "late", "failed"):
        return []
    if row.kind == "leave":
        if user.role in DORM_ADMIN_ROLES or user.role == ROLE_TEACHER:
            return ["approved", "rejected"]
        if user.role == ROLE_STUDENT:
            return ["cancelled"]
    elif row.kind == "hygiene" and user.role in DORM_OPERATOR_ROLES:
        return ["done"]
    elif row.kind in (*CHECK_KINDS, "discipline") and user.role in DORM_STAFF_ROLES:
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
    require(row.kind in CHECK_KINDS and row.day == school_now().date(), "仅可更正当日查寝", 422)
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
    row.leave_reason = "" if body.status == "on_leave" else None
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
        if kind in CHECK_KINDS:
            require(body.status in ("present", "on_leave", "late", "absent"), "查寝状态无效", 422)
            if body.status == "on_leave":
                values["leave_reason"] = ""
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
    scope = scoped_records(db, user).filter(Record.id == record_id)
    # 与直接调宿保持学生、入住、申请的加锁顺序。
    if user.role == ROLE_DEYU_DIRECTOR and body.status == "approved":
        transfer = scope.filter(Record.kind == "transfer").first()
        if transfer:
            db.query(User).filter_by(id=transfer[1]).with_for_update().first()
            db.query(Stay).filter_by(id=transfer[0].stay_id).with_for_update().first()
    result = scope.populate_existing().with_for_update(of=Record).first()
    require(result)
    row, sid = result
    require(body.status in allowed_actions(user, row), "无权处理或记录已更新")
    require(body.reply or body.status not in ("rejected", "done"), "请填写处理结果", 422)
    if row.kind == "transfer" and body.status == "approved":
        head = db.get(User, row.actor_id)
        require(head.role == ROLE_TEACHER and head.status == USER_STATUS_ACTIVE and db.query(User.id).filter(
            User.id == sid, User.id.in_(student_scope(db, head))
        ).first(), "申请人已非当前班主任，请驳回后重新申请", 409)
        row.status, row.reply, row.handler_id = body.status, body.reply, user.id
        return apply_move(Move(student_id=sid, stay_id=row.stay_id, room_id=row.room_id, bed=row.target_bed),
                          db, user, approval=row)
    if body.status == "explain":
        require(body.reply, "请填写请假理由", 422)
        row.leave_reason = body.reply
    elif row.kind in CHECK_KINDS:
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
def night_history(student_id: int, start: date, end: date, db: Database, user: HistoryViewer,
                  kind: CheckKind = "evening"):
    require(start <= end <= school_now().date(), "请检查起止日期，不能晚于今天", 422)
    require((end - start).days < 366, "一次最多查看 366 天", 422)
    stays = scoped_stays(db, user).filter(Stay.student_id == student_id).all()
    require(stays, "无权查看或没有入住记录")

    locations, nights = {}, {}
    for stay, room, building in stays:
        locations[stay.id] = f"{building.name} {room.number} · {stay.bed}床"
        # 以学校日期的当日床位补齐未查。退宿当天不补，调寝时也不为旧床位重复补记。
        first = max(start, stay.created_at.astimezone(SCHOOL_TZ).date())
        stop = end + timedelta(days=1)
        if stay.ended_at:
            stop = min(stop, stay.ended_at.astimezone(SCHOOL_TZ).date())
        for offset in range((stop - first).days):
            nights[first + timedelta(days=offset)] = stay.id

    rows = []
    # 按当时的入住编号读取，包括退宿或调寝当天已登记的事实。
    for record, _ in scoped_records(db, user).filter(
        Record.stay_id.in_(locations.keys()), Record.kind == kind, Record.day.between(start, end)
    ).order_by(Record.id.desc()):
        nights.pop(record.day, None)
        rows.append({"day": record.day, "location": locations[record.stay_id], "status": record.status})

    # 已准假可跟随学生调寝，只在可见床位的未登记的时段上标记，不返回假条内容。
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


def attendance_classes(db, boundary, ids, user):
    classes = {c.id: c for c in db.query(Class)}
    heads = {c.id: [c.teacher_id] for c in classes.values()}
    for link in db.query(ClassTeacher).filter_by(role="head_teacher").order_by(ClassTeacher.id):
        if link.teacher_id not in heads[link.class_id]:
            heads[link.class_id].append(link.teacher_id)
    head_ids = {i for group in heads.values() for i in group}
    names = dict(db.query(User.id, User.name).filter(User.id.in_(head_ids)).all())
    roster, _ = roster_at(db, boundary, classes)
    by_student = defaultdict(list)
    for member, _student in roster:
        if member.student_id in ids:
            by_student[member.student_id].append(classes[member.class_id])

    def priority(c):
        # 兼报短期班、1V1 时只计一人。班主任优先显示本人带的班级。
        return (
            user.role == ROLE_TEACHER and user.id not in heads[c.id],
            not (c.school_year_starts_on <= boundary.date() <= c.school_year_ends_on),
            c.class_type != "全年班",
            -c.school_year_starts_on.toordinal(),
            c.id,
        )

    result = {}
    for sid, options in by_student.items():
        cls = min(options, key=priority)
        result[sid] = cls.name + "".join(f"（{names[i]}）" for i in heads[cls.id] if names.get(i))
    return result


@router.get("/attendance")
def attendance(day: date, db: Database, user: HistoryViewer, kind: CheckKind = "evening"):
    today = school_now().date()
    require(day <= today, "出勤日期不能晚于今天", 422)
    boundary = datetime.combine(day, time.max, tzinfo=SCHOOL_TZ)
    # 当日床位补齐未查。当天调寝、退宿仍保留该时段已有记录，多次登记取最后一条。
    stays = scoped_stays(db, user).filter(
        Stay.created_at <= boundary, or_(Stay.ended_at.is_(None), Stay.ended_at > boundary)
    )
    labels = {s.student_id: s.roster_class for s, _, _ in stays}
    states = {sid: "unchecked" for sid in labels}
    for sid in approved_ids(db, list(labels), day):
        states[sid] = "on_leave"
    checks = (
        scoped_records(db, user).add_columns(Stay.roster_class)
        .filter(Record.kind == kind, Record.day == day).order_by(Record.id)
    )
    reasons = {}
    for record, sid, roster_class in checks:
        labels.setdefault(sid, roster_class)
        states[sid] = record.status
        if record.status == "on_leave" and user.role in DORM_ADMIN_ROLES:
            reasons[sid] = record.leave_reason

    # 走读没有所属楼栋，宿管不可由报表反查校级数据。空宿舍号不代表走读。
    counts_only = user.role == ROLE_DORM
    if not counts_only:
        day_students = db.query(User.id).filter(
            User.role == ROLE_STUDENT, User.status == USER_STATUS_ACTIVE,
            User.residence_type == "day", User.created_at <= boundary,
        )
        if user.role == ROLE_TEACHER:
            day_students = day_students.filter(User.id.in_(student_scope(db, user)))
        for (sid,) in day_students:
            states.setdefault(sid, "day")

    classes = attendance_classes(db, boundary, states, user) if states else {}
    groups = {}
    for sid, name in db.query(User.id, User.name).filter(User.id.in_(states)).order_by(User.name, User.id):
        title = classes.get(sid) or labels.get(sid) or "未填班级"
        row = groups.setdefault(title, dict(
            name=title, expected=0, actual=0, day=0, late=0, leave=0, absent=0, unchecked=0,
            leave_names=[], late_names=[], absent_names=[],
        ))
        state = states[sid]
        row["expected"] += 1
        if state in ("present", "late"):
            row["actual"] += 1
        if state == "present":
            continue
        key = "leave" if state == "on_leave" else state
        row[key] += 1
        # 宿管图片按班统计，接口也不下发学生姓名和请假理由。
        if not counts_only and key in ("leave", "late", "absent"):
            if key == "leave" and user.role in DORM_ADMIN_ROLES:
                reason = reasons.get(sid)
                if reason is not None:
                    name += f"（{reason or '待补理由'}）"
            row[key + "_names"].append(name)
    scope = {ROLE_DORM: "所管楼栋", ROLE_TEACHER: "所带学生"}.get(user.role, "全校")
    return {"day": day, "kind": kind, "scope": scope, "include_day": not counts_only,
            "counts_only": counts_only, "rows": list(groups.values())}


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
    head = user.role == ROLE_TEACHER and student_id is None
    operate = user.role in DORM_OPERATOR_ROLES and student_id is None
    stays = scoped_stays(db, user)
    if student_id is not None:
        stays = stays.filter(Stay.student_id == student_id)
    if family:
        stays = stays.filter(Stay.ended_at.is_(None))
    stays = stays.order_by(Stay.id.desc()).all()
    locations = {s.id: f"{b.name} {r.number} · {s.bed}床" for s, r, b in stays}
    active = {s.student_id: s for s, _, _ in stays if s.ended_at is None}
    # 班主任只能看到本班学生及可分配的空床，分组人数也按班级范围计算。
    room_info = {r.id: (b.name, r.number) for s, r, b in stays if s.ended_at is None}
    names = db.query(User.id, User.name, User.username, User.dorm_number, User.residence_type).filter(User.role == ROLE_STUDENT)
    if head:
        names = names.filter(User.id.in_(student_scope(db, user)), or_(
            User.status == USER_STATUS_ACTIVE, User.id.in_({s.student_id for s, _, _ in stays})
        ))
    elif setup:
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
            beds = r.student_beds()
            slots = sorted(r.staff_slots(), key=lambda s: s["bed"])
            staff = {str(s["bed"]): s["name"] for s in slots}
            rooms[r.id] = {
                "id": r.id,
                "name": f"{b.name} {r.number}",
                "capacity": r.capacity,
                "building_name": b.name,
                "room_number": r.number,
                "staff_beds": staff,
                "staff_slots": slots,
                "reserved": [n for n in range(1, r.capacity + 1) if n not in beds and str(n) not in staff],
                "free": beds,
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
    awaiting = Record.kind.in_(CHECK_KINDS) & (Record.status == "on_leave") & (Record.leave_reason == "")
    if user.role not in (*DORM_ADMIN_ROLES, ROLE_TEACHER):
        awaiting = False
    q = scoped_records(db, user).filter(
        or_(awaiting, Record.status.notin_(["present", "on_leave"]), Record.day == day),
        or_(
            awaiting,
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
            marks[sid] = dict.fromkeys(CHECK_KINDS, "excused")
    destinations = {}
    if head:
        destinations = {r.id: f"{b.name} {r.number}" for r, b in db.query(Room, Building).join(Building)}
    elif setup:
        destinations = {r["id"]: r["name"] for r in rooms.values()}
    items = q.order_by(Record.id.desc()).all()
    applicants = {row.actor_id for row, _ in items if row.kind == "transfer"}
    applicant_names = dict(db.query(User.id, User.name).filter(User.id.in_(applicants)).all()) if applicants else {}
    for row, sid in items:
        if sid and sid not in users:
            continue
        if not family and first <= row.day < last and sid:
            if row.kind in CHECK_KINDS:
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
        location = locations.get(row.stay_id) or rooms.get(row.room_id, {}).get("name", "")
        if row.kind == "transfer":
            location += f" → {destinations.get(row.room_id, '')} · {row.target_bed}床"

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
                "location": location,
                "classes": "、".join(classes[sid]) if sid and not family else "",
                "applicant": applicant_names.get(row.actor_id) if row.kind == "transfer" else None,
                "leave_reason": row.leave_reason if user.role in (*DORM_ADMIN_ROLES, ROLE_TEACHER) else None,
                "actions": actions,
            }
        )
    students = []
    for sid, u in users.items():
        stay = active.get(sid)
        if not stay and not family and not setup and not head and student_id is None:
            continue
        students.append(
            {
                "id": sid,
                "name": u.name,
                "classes": "、".join(classes[sid]) or (
                    stay.roster_class if not family and stay and stay.roster_class else ""
                ),
                "number": u.username if setup or head else "",
                "legacy": u.dorm_number if (setup or head) and not stay else "",
                "residence_type": u.residence_type if setup or head else None,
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
        "leave_summary": setup,
        "head": head,
        "free_rooms": available_rooms(db) if head else [],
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
