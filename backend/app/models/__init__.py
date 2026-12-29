from app.core.database import Base  # noqa: F401
from app.models.dormitory import DormBuilding, DormRoom, DormStay, DormRecord  # noqa: F401
from app.models.user import User  # noqa: F401
from app.models.family_access import FamilyAccessLog  # noqa: F401
from app.models.class_ import Class, ClassStudent, ClassTeacher, StudentGuardian, StudentConsultant  # noqa: F401
from app.models.invite import InviteCode  # noqa: F401
from app.models.class_transfer import ClassTransferBatch, ClassTransferItem  # noqa: F401
from app.models.student_case import (  # noqa: F401
    CaseAuditLog,
    CaseCycle,
    CaseDiagnosis,
    CaseEvidenceLink,
    CaseGoal,
    CaseImportBatch,
    CaseImportDocument,
    CaseReview,
    CaseStudentProfile,
    CaseTask,
    CaseVersion,
    StudentCase,
    SubjectPlan,
    SubjectSuggestion,
    TaskCheckin,
)
from app.models.weekly_score import WeeklyTestScore, WeeklyScoreEvaluation  # noqa: F401
from app.models.case_points import CaseStageCompletion, StudentPointsReport  # noqa: F401
from app.models.monthly_report import MonthlyReport, MonthlyReportEvaluation  # noqa: F401
from app.models.monthly_sms import MonthlySmsDelivery  # noqa: F401
from app.models.user_external_identity import ConsumedWxBindTicket, UserExternalIdentity  # noqa: F401
from app.models.timetable import TimetableEntry  # noqa: F401
from app.models.period_time import PeriodTime  # noqa: F401
from app.models.legacy_knowledge import (  # noqa: F401
    KnowledgePoint,
    Question,
    QuestionKnowledgePoint,
    StudentKnowledgeStat,
)
