from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class CaseCycleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    school_year: str = Field(min_length=4, max_length=16)
    starts_on: date
    ends_on: date

    @model_validator(mode="after")
    def validate_dates(self):
        if self.ends_on < self.starts_on:
            raise ValueError("周期结束日期不能早于开始日期")
        return self


class CaseCycleOut(CaseCycleCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    grade: str
    is_active: bool


class StudentCaseCreate(BaseModel):
    cycle_id: int
    student_id: int
    # 班级可选：咨询老师可先建档后入班；不传时按学生所在班级自动归属，无班级则建无班级档案
    class_id: int | None = None
    owner_teacher_id: int
    overall_problem: str = ""
    admission_target: str = ""
    current_summary: str = ""
    parent_evaluation: str = Field(default="", max_length=4000)
    primary_needs: str = Field(default="", max_length=4000)


class StudentCaseUpdate(BaseModel):
    overall_problem: str | None = None
    admission_target: str | None = None
    current_summary: str | None = None
    owner_teacher_id: int | None = None
    change_reason: str = Field(default="", max_length=500)


class StudentCaseTransition(BaseModel):
    target_status: Literal[
        "draft", "pending_confirmation", "revision_required", "executing", "pending_review", "adjusted", "archived"
    ]
    reason: str = Field(default="", max_length=500)


class AdminCaseStatusChange(StudentCaseTransition):
    expected_status: str = Field(min_length=1, max_length=32)
    reason: str = Field(min_length=1, max_length=500)


class StudentCaseOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    cycle_id: int
    student_id: int
    class_id: int | None
    owner_teacher_id: int
    overall_problem: str
    admission_target: str
    current_summary: str
    status: str
    version: int
    created_at: datetime
    updated_at: datetime
    student_name: str | None = None
    class_name: str | None = None
    class_starts_on: date | None = None


class CaseStudentProfileUpsert(BaseModel):
    student_name: str = Field(default="", max_length=64)
    gender: str = Field(default="", max_length=16)
    ethnicity: str = Field(default="", max_length=32)
    source_school: str = Field(default="", max_length=128)
    grade: str = Field(default="", max_length=32)
    dorm_number: str = Field(default="", max_length=32)
    parent_evaluation: str = Field(default="", max_length=4000)
    primary_needs: str = Field(default="", max_length=4000)
    allergy_history: str = Field(default="", max_length=2000)
    underlying_conditions: str = Field(default="", max_length=2000)
    other_health_notes: str = Field(default="", max_length=2000)
    allergy_visible: bool = Field(default=True, description="过敏史是否对非校长角色可见")
    underlying_conditions_visible: bool = Field(default=True, description="隐性疾病是否对非校长角色可见")
    other_health_notes_visible: bool = Field(default=True, description="其他健康信息是否对非校长角色可见")
    health_visible: bool = Field(default=True, description="体检史是否对非校长角色可见")
    parent_name: str = Field(default="", max_length=64)
    parent_phone: str = Field(default="", max_length=32)
    parent_relationship: str = Field(default="", max_length=24)
    entrance_scores: str = Field(default="", max_length=2000, description="入学成绩（总分及各科明细，兼容旧版）")
    entrance_total_score: int | None = Field(default=None, ge=0, le=750, description="入学总分")
    entrance_chinese: int | None = Field(default=None, ge=0, le=150)
    entrance_math: int | None = Field(default=None, ge=0, le=150)
    entrance_english: int | None = Field(default=None, ge=0, le=150)
    entrance_physics: int | None = Field(default=None, ge=0, le=150)
    entrance_chemistry: int | None = Field(default=None, ge=0, le=150)
    entrance_biology: int | None = Field(default=None, ge=0, le=150)
    entrance_politics: int | None = Field(default=None, ge=0, le=150)
    entrance_history: int | None = Field(default=None, ge=0, le=150)
    entrance_geography: int | None = Field(default=None, ge=0, le=150)


class CaseStudentProfileOut(CaseStudentProfileUpsert):
    dorm_managed: bool = False
    residence_type: Literal["day", "boarding"] | None = None
    model_config = ConfigDict(from_attributes=True)
    id: int | None = None
    student_case_id: int


class CaseVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    student_case_id: int
    version: int
    snapshot: Any
    change_reason: str
    created_by: int
    created_at: datetime


class SubjectPlanUpsert(BaseModel):
    subject: str = Field(min_length=1, max_length=32)
    teacher_id: int
    teacher_name: str = Field(default="", max_length=64)
    problem_location: str = ""
    cause_analysis: str = ""
    struggle_goal: str = ""
    gaokao_requirement: str = ""
    reinforcement: str = ""


class SubjectPlanOut(SubjectPlanUpsert):
    model_config = ConfigDict(from_attributes=True)
    id: int
    student_case_id: int
    status: str


class SubjectPlanAssignment(BaseModel):
    teacher_id: int


class SubjectTeacherOption(BaseModel):
    teacher_id: int
    teacher_name: str
    subject: str


class SubjectSuggestionCreate(BaseModel):
    subject: str = Field(min_length=1, max_length=32)
    content: str = Field(min_length=1, max_length=4000)


class SubjectSuggestionOut(SubjectSuggestionCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    student_case_id: int
    teacher_id: int
    status: str
    created_at: datetime


class CaseGoalCreate(BaseModel):
    goal_type: Literal["gaokao_total", "stage_total", "subject_score", "knowledge_block"]
    subject: str = Field(default="", max_length=32)
    title: str = Field(min_length=1, max_length=128)
    baseline_value: float | None = None
    target_value: float | None = None
    deadline: date | None = None


class CaseGoalOut(CaseGoalCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    student_case_id: int
    status: str


class CaseTaskCreate(BaseModel):
    subject: str = Field(default="", max_length=32)
    title: str = Field(min_length=1, max_length=160)
    description: str = ""
    cadence: Literal["daily", "weekly", "monthly"]
    starts_on: date
    due_on: date
    # 新口径：每天每任务满分 1 分，单科每周封顶 7 分。points 仅兼容历史，统一为 1。
    points: int = Field(default=1, ge=1, le=1000)
    # 周任务每周执行次数：cadence=weekly 时必填 1-7
    weekly_times: int | None = Field(default=None, ge=1, le=7, description="周任务每周执行次数")

    @model_validator(mode="after")
    def validate_dates(self):
        if self.due_on < self.starts_on:
            raise ValueError("任务截止日期不能早于开始日期")
        if self.cadence == "weekly" and self.weekly_times is None:
            raise ValueError("周计划必须明确每周执行次数（1-7次）")
        if self.cadence != "weekly" and self.weekly_times is not None:
            raise ValueError("仅周计划需要填写每周执行次数")
        return self


class CaseTaskOut(BaseModel):
    """出参不做 weekly_times 必填校验：历史周任务可能为空，前端显示为待补充。"""

    model_config = ConfigDict(from_attributes=True)

    subject: str = ""
    title: str
    description: str = ""
    cadence: Literal["daily", "weekly", "monthly"]
    starts_on: date
    due_on: date
    points: int = 1
    weekly_times: int | None = None
    id: int
    student_case_id: int
    version: int = 1
    status: str
    created_by: int


class TaskCheckinCreate(BaseModel):
    # 打卡即得满分 1 分：前端不再填写完成度，缺省按 100% 计。
    completion_rate: int = Field(default=100, ge=0, le=100)
    self_check: str = Field(default="", max_length=2000)
    # 每日记录日期：班主任代记哪一天的执行，缺省为当天
    log_date: date | None = None


class CheckinAttachmentOut(BaseModel):
    object_name: str
    filename: str
    content_type: str
    size: int
    url: str


class TaskCheckinOut(TaskCheckinCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    task_id: int
    student_id: int
    earned_points: float = 0.0
    checked_in_at: datetime
    attachments: list[CheckinAttachmentOut] = []


class CaseReviewCreate(BaseModel):
    task_id: int | None = None
    review_level: Literal["subject", "head_teacher", "school", "principal", "deyu"]
    subject: str = Field(default="", max_length=32)
    problem: str = Field(default="", max_length=4000)
    corrective_action: str = Field(default="", max_length=4000)
    correction_due_on: date | None = None
    recheck_result: str = Field(default="", max_length=4000)


class CaseReviewOut(CaseReviewCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    student_case_id: int
    reviewer_id: int
    decision: str = ""
    workflow_status: str = "closed"
    target_version: int | None = None
    assigned_to: int | None = None
    visibility: str = "shared"
    resubmitted_at: datetime | None = None
    resolved_at: datetime | None = None
    reviewed_at: datetime


class DeyuReviewDecision(BaseModel):
    decision: Literal["approved", "changes_requested"]
    subject: str = Field(default="", max_length=32)
    problem: str = Field(default="", max_length=4000)
    corrective_action: str = Field(default="", max_length=4000)
    correction_due_on: date | None = None


class TaskChangeRequestCreate(BaseModel):
    reason: str = Field(min_length=1, max_length=2000)


class TaskChangeDecide(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str = Field(default="", max_length=2000)


class TaskChangeRequestOut(BaseModel):
    id: int
    case_id: int
    student_id: int | None = None
    student_name: str | None = None
    class_id: int | None = None
    class_name: str | None = None
    task_id: int
    task_title: str = ""
    subject: str = ""
    reason: str = ""
    reviewer_id: int
    reviewed_at: datetime


class GuardianAccountOut(BaseModel):
    id: int
    parent_id: int
    username: str
    name: str
    relationship: str


class StudentCaseDetail(StudentCaseOut):
    education_stage: str | None = None
    viewer_role: str = ""
    can_manage: bool = False
    editable_subjects: list[str] = []
    can_assign_subjects: bool = False
    subject_teacher_options: list[SubjectTeacherOption] = []
    student_profile: CaseStudentProfileOut
    guardian_accounts: list[GuardianAccountOut] = []
    subject_plans: list[SubjectPlanOut] = []
    goals: list[CaseGoalOut] = []
    tasks: list[CaseTaskOut] = []
    task_checkins: list[TaskCheckinOut] = []
    reviews: list[CaseReviewOut] = []


class CaseProgressOut(BaseModel):
    total: int
    draft: int
    pending_confirmation: int
    revision_required: int
    executing: int
    pending_review: int
    adjusted: int
    archived: int
    overdue_tasks: int
    long_unreviewed: int


class CaseImportBatchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    batch_key: str
    scope_grade: str
    source_root: str
    selected_students: Any
    status: str
    summary: Any
    created_by: int
    created_at: datetime
    finished_at: datetime | None


class CaseImportDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    batch_id: int
    student_case_id: int | None
    detected_student_name: str
    detected_subject: str
    original_path: str
    original_filename: str
    file_ext: str
    file_hash: str
    source_version: int
    file_size: int
    parsed_fields: Any
    status: str
    conflict_reason: str
    imported_at: datetime
