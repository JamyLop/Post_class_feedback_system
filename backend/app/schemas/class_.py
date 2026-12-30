from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.user import StudentResidence

EducationStage = Literal["初中", "高中"]
ClassType = Literal["短期班", "全年班", "集训班", "1V1"]
ShortTermType = Literal["暑假班", "寒假班"]
ClassName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]


def validate_class_category(
    education_stage: str,
    grade: str,
    class_type: str,
    short_term_type: str | None,
) -> None:
    """校验班级分类的联动规则，防止绕过前端提交非法组合。"""
    stage_grades = {
        "初中": {"初一", "初二", "初三"},
        "高中": {"高一", "高二", "高三"},
    }
    if grade not in stage_grades[education_stage]:
        raise ValueError(f"{education_stage}不能选择年级“{grade}”")
    if class_type == "集训班" and education_stage != "高中":
        raise ValueError("集训班仅限高中")
    if class_type == "短期班" and short_term_type is None:
        raise ValueError("短期班必须选择暑假班或寒假班")
    if class_type != "短期班" and short_term_type is not None:
        raise ValueError("只有短期班可以设置暑假班或寒假班")


class ClassCreate(BaseModel):
    name: ClassName
    education_stage: EducationStage
    grade: str = Field(min_length=1, max_length=32)
    class_type: ClassType
    short_term_type: ShortTermType | None = None
    school_year: str = Field(default="2026-2027", min_length=4, max_length=16)
    school_year_starts_on: date | None = None
    school_year_ends_on: date | None = None
    # 新建班级由德育主任操作，必须指定分配的班主任（teacher_id）。
    # 兼容历史调用：班主任/管理员不传时由后端按创建人兜底。
    teacher_id: int | None = Field(default=None, description="分配的班主任用户ID")

    @model_validator(mode="after")
    def validate_category(self):
        validate_class_category(
            self.education_stage, self.grade, self.class_type, self.short_term_type
        )
        if self.school_year_starts_on is None:
            try:
                start_year = int(self.school_year.split("-", 1)[0])
            except (TypeError, ValueError):
                start_year = date.today().year
            self.school_year_starts_on = date(start_year, 8, 1)
        if self.school_year_ends_on is None:
            try:
                end_year = int(self.school_year.split("-", 1)[1])
            except (TypeError, ValueError, IndexError):
                try:
                    start_year = int(self.school_year.split("-", 1)[0])
                except (TypeError, ValueError):
                    start_year = date.today().year
                end_year = start_year + 1
            self.school_year_ends_on = date(end_year, 7, 31)
        if self.school_year_ends_on <= self.school_year_starts_on:
            raise ValueError("结束时间必须晚于开始时间")
        return self


class ClassUpdate(BaseModel):
    name: ClassName | None = None
    education_stage: EducationStage | None = None
    grade: str | None = None
    class_type: ClassType | None = None
    short_term_type: ShortTermType | None = None
    school_year: str | None = Field(default=None, min_length=4, max_length=16)
    school_year_starts_on: date | None = None
    school_year_ends_on: date | None = None
    # 德育主任可重新分配班主任
    teacher_id: int | None = Field(default=None, description="重新分配的班主任用户ID")


class ClassOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    education_stage: EducationStage
    grade: str
    class_type: ClassType
    short_term_type: ShortTermType | None
    school_year: str
    school_year_starts_on: date
    school_year_ends_on: date
    teacher_id: int
    # 班主任姓名（列表展示用，由后端按 teacher_id 回填）
    teacher_name: str = ""


class EnrollmentResidence(StudentResidence):
    room_id: int | None = Field(None, ge=1)
    bed: int | None = Field(None, ge=1)

    @model_validator(mode="after")
    def check_bed(self):
        if (self.room_id is None) != (self.bed is None) or (self.bed and self.residence_type != "boarding"):
            raise ValueError("住校分床请同时选择房间和床位")
        return self


class StudentAdd(BaseModel):
    student_ids: list[int] = Field(min_length=1)
    residences: dict[int, EnrollmentResidence] = Field(default_factory=dict)
    enrollment_month: int | None = Field(
        default=None, ge=1, le=12,
        description="入学月份；传入时临时账号（ZX开头）按班级学号规则重编，位号自动取空位",
    )


class StudentCreateAndEnroll(EnrollmentResidence):
    """班主任在班级内直接新建学生并入班，仅需录入档案信息，账号自动生成。"""

    name: str = Field(min_length=1, max_length=64, description="学生姓名")
    gender: str = Field(default="", max_length=16, description="性别")
    ethnicity: str = Field(default="", max_length=32, description="民族")
    grade: str = Field(default="", max_length=32, description="年级")
    source_school: str = Field(default="", max_length=128, description="生源地学校")
    channel: str = Field(default="", max_length=64, description="生源渠道")
    consultant_id: int | None = Field(default=None, description="咨询老师ID（选填）")
    enrollment_month: int = Field(default=7, ge=1, le=12, description="入学月份")
    seat_number: int = Field(ge=1, le=99, description="班级位号")


class ClassStudentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    name: str
    channel: str = ""
