"""Explicit allowlist DTOs for learner progress and the Instructor dashboard.

No case identity, private truth, expected answers, rubric hints or AI rationale:
exams expose only status, timestamps and the latest total score (SRS D-04).
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.http_models import Meta, StrictModel

ExamStatus = Literal[
    "in_progress", "submitted", "needs_review", "passed", "failed", "expired", "reset"
]


class LevelProgress(StrictModel):
    level_id: UUID
    ordinal: int = Field(ge=1)
    title: str
    unlocked: bool
    lessons_total: int = Field(ge=0)
    lessons_completed: int = Field(ge=0)
    exam_case_count: int = Field(ge=0)
    passed_attempt_count: int = Field(ge=0)


class PracticeSummary(StrictModel):
    cases_answered: int = Field(ge=0)
    submissions: int = Field(ge=0)
    classification_correct: int = Field(ge=0)
    evidence_correct: int = Field(ge=0)


class WrittenSummary(StrictModel):
    submissions: int = Field(ge=0)


class RunSummary(StrictModel):
    training_total: int = Field(ge=0)
    training_completed: int = Field(ge=0)


class ExamHistoryItem(StrictModel):
    attempt_id: UUID
    level_id: UUID
    level_title: str
    status: ExamStatus
    score: int | None = Field(default=None, ge=0)
    max_score: int | None = Field(default=None, ge=0)
    started_at: datetime
    submitted_at: datetime | None
    finalized_at: datetime | None


class ProgressSummary(StrictModel):
    user_id: UUID
    display_name: str
    levels: list[LevelProgress]
    practice: PracticeSummary
    written: WrittenSummary
    runs: RunSummary
    exams: list[ExamHistoryItem]


class ProgressEnvelope(StrictModel):
    data: ProgressSummary
    meta: Meta


class LearnerOverview(StrictModel):
    user_id: UUID
    display_name: str
    lessons_total: int = Field(ge=0)
    lessons_completed: int = Field(ge=0)
    highest_unlocked_ordinal: int = Field(ge=1)
    exams_in_progress: int = Field(ge=0)
    exams_awaiting_review: int = Field(ge=0)
    exams_passed: int = Field(ge=0)
    exams_failed: int = Field(ge=0)
    last_activity_at: datetime | None


class DashboardData(StrictModel):
    learners: list[LearnerOverview]
    needs_review_total: int = Field(ge=0)


class DashboardEnvelope(StrictModel):
    data: DashboardData
    meta: Meta
