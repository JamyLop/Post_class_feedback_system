from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class TimetableEntryCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    class_id: int
    teacher_id: int | None = None
    subject: str = Field(min_length=1, max_length=32)
    weekday: int = Field(ge=1, le=7)
    period: int = Field(ge=1, le=12)
    classroom: str = Field(default="", max_length=64)


class TimetableEntryUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    class_id: int | None = None
    teacher_id: int | None = None
    subject: str | None = Field(default=None, min_length=1, max_length=32)
    weekday: int | None = Field(default=None, ge=1, le=7)
    period: int | None = Field(default=None, ge=1, le=12)
    classroom: str | None = Field(default=None, max_length=64)


class TimetableEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    class_id: int | None
    class_name: str = ""
    teacher_id: int | None
    teacher_name: str = ""
    subject: str
    weekday: int
    period: int
    classroom: str
    start_time: str = ""
    end_time: str = ""


class ObservationCreate(BaseModel):
    entry_id: int
    lesson_date: date


class LessonEvaluation(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    rating: int | None = Field(default=None, ge=1, le=5, strict=True)
    comment: str = Field(min_length=1, max_length=2000)


class ObservationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    observer_name: str
    can_edit: bool
    entry_id: int | None
    lesson_date: date
    class_name: str
    teacher_name: str
    subject: str
    classroom: str
    period: int
    start_time: str
    end_time: str
    rating: int | None
    comment: str
