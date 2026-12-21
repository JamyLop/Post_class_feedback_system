import re
from datetime import date, datetime
from typing import Annotated, Any
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def validate_review(value: str) -> str:
    value = value.strip()
    # 新版三项格式必须完整；旧客户端的自由文本仍可读取、保存。
    if value.startswith("【总结】"):
        match = re.fullmatch(r"【总结】\n([\s\S]*?)\n\n【问题】\n([\s\S]*?)\n\n【计划】\n([\s\S]*)", value)
        if not match or not all(part.strip() for part in match.groups()):
            raise ValueError("请完整填写总结、问题、计划")
        # 三栏分别校验；最低字数不包含空白，也不计入结构标题。
        for label, part in zip(("总结", "问题"), match.groups()[:2]):
            if len(re.sub(r"\s", "", part)) < 50:
                raise ValueError(f"{label}至少填写50字（不含空白）")
    return value


class MonthlyWritingStartIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    report_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    scope: Literal["初中学科", "高中学科", "德育"]
    class_ids: list[Annotated[int, Field(strict=True, gt=0)]] = Field(min_length=1)


class MonthlyReportScopeIn(BaseModel):
    student_id: int
    class_id: int
    month_label: str = Field(pattern=r"^\d{4}-\d{2}$", description="YYYY-MM")
    student_case_id: int | None = None


class MonthlyReportUpdateIn(BaseModel):
    final_content: str = Field(min_length=1, max_length=8000)

    @field_validator("final_content")
    @classmethod
    def require_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("请填写评定内容")
        return validate_review(value)


class MonthlyReportCreateIn(MonthlyReportScopeIn, MonthlyReportUpdateIn):
    evaluation_role: Literal["head_teacher", "subject_teacher"] | None = None


class MonthlyEvaluationSave(BaseModel):
    # 评价人由登录身份和班级任课关系确定，拒绝客户端指定评价人。
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=2000)

    @field_validator("content", mode="before")
    @classmethod
    def strip_content(cls, value):
        return validate_review(value) if isinstance(value, str) else value


class MonthlyEvaluationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    teacher_id: int
    teacher_name: str
    teacher_role: str
    subject: str = ""
    content: str
    created_at: datetime
    updated_at: datetime


class MonthlyReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    student_id: int
    class_id: int
    student_case_id: int | None
    month_label: str
    period_start: date
    period_end: date
    status: str
    input_snapshot: Any
    ai_content: str
    final_content: str
    model_name: str
    prompt_version: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    duration_ms: int
    error_message: str
    reviewed_by: int | None
    generated_at: datetime | None
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime
    student_name: str | None = None
    class_name: str | None = None
    evaluations: list[MonthlyEvaluationOut] = Field(default_factory=list)
    can_evaluate: bool = False
    can_manage: bool = False
    can_publish: bool = False
    evaluation_subject: str = ""


class DeyuMonthlyReportOut(BaseModel):
    """德育查阅只返回班主任正文，避免同一份报告中的学科评价和快照外泄。"""
    model_config = ConfigDict(extra="forbid")

    id: int
    student_name: str
    class_name: str
    month_label: str
    final_content: str
    can_manage: Literal[False] = False
    can_publish: Literal[False] = False
    can_evaluate: Literal[False] = False


class MonthlyWritingStatusItem(BaseModel):
    student_id: int
    student_name: str
    class_id: int
    class_name: str
    month_label: str
    teacher_role: str
    subject: str
    report_id: int | None
    writing_status: Literal["written", "unwritten"]
    teacher_id: int | None = None
    teacher_name: str = ""
    can_edit: bool = False
    blocked_reason: str = ""
    assignment_required: bool = False


class MonthlyWritingStudentItem(BaseModel):
    student_id: int
    student_name: str
    class_id: int
    class_name: str
    month_label: str
    total: int
    written: int
    unwritten: int
    initial_required: bool = False


class MonthlyWritingStatusOut(BaseModel):
    total: int
    written: int
    unwritten: int
    filtered_total: int
    items: list[MonthlyWritingStatusItem]
    students: list[MonthlyWritingStudentItem] = []
    student_total: int = 0


class MonthlyReportMonthIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month_label: str = Field(pattern=r"^\d{4}-\d{2}$")
    teacher_role: Literal["head_teacher", "subject_teacher"]
    subject: str = Field(min_length=1, max_length=32)
    teacher_id: int | None = None
