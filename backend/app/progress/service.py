"""Read-only progress projections shared by learner history, exports and the Instructor view."""

import csv
import io
from collections.abc import Iterable, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.grading.rubric import FOUNDATIONS_RUBRIC
from app.learning.access import PASSED_ATTEMPTS_SQL
from app.progress.models import (
    ExamHistoryItem,
    LevelProgress,
    PracticeSummary,
    ProgressSummary,
    RunSummary,
    WrittenSummary,
)

MAX_SCORE = 2 * len(FOUNDATIONS_RUBRIC.criteria)
EXAM_HISTORY_LIMIT = 100


async def build_summary(session: AsyncSession, user_id: UUID) -> ProgressSummary:
    user = (
        (
            await session.execute(
                text("SELECT id,display_name FROM app.users WHERE id=:user"), {"user": user_id}
            )
        )
        .mappings()
        .one()
    )
    level_rows = (
        (
            await session.execute(
                text(f"""SELECT l.id,l.ordinal,l.title,
                (l.ordinal=1 OR EXISTS(SELECT 1 FROM app.level_unlocks u
                    WHERE u.user_id=:user AND u.level_id=l.id)) AS unlocked,
                (SELECT count(*) FROM app.lessons s WHERE s.level_id=l.id
                    AND s.published_at<=now()) AS lessons_total,
                (SELECT count(*) FROM app.lessons s JOIN app.user_lesson_progress p
                    ON p.lesson_id=s.id AND p.lesson_version=s.version
                    WHERE s.level_id=l.id AND s.published_at<=now()
                    AND p.user_id=:user AND p.completed_at IS NOT NULL) AS lessons_completed,
                (SELECT count(*) FROM app.exam_cases c WHERE c.level_id=l.id AND c.enabled)
                    AS exam_case_count,
                ({PASSED_ATTEMPTS_SQL.replace(":level", "l.id")}) AS passed_attempt_count
                FROM app.learning_levels l WHERE l.enabled ORDER BY l.ordinal"""),
                {"user": user_id},
            )
        )
        .mappings()
        .all()
    )
    practice = (
        (
            await session.execute(
                text("""SELECT count(DISTINCT case_id) AS cases_answered,
                count(*) AS submissions,
                count(*) FILTER (WHERE (feedback_json->>'classification_correct')::boolean)
                    AS classification_correct,
                count(*) FILTER (WHERE (feedback_json->>'evidence_correct')::boolean)
                    AS evidence_correct
                FROM app.practice_answers WHERE owner_user_id=:user"""),
                {"user": user_id},
            )
        )
        .mappings()
        .one()
    )
    written = await session.scalar(
        text("SELECT count(*) FROM app.written_submissions WHERE owner_user_id=:user"),
        {"user": user_id},
    )
    runs = (
        (
            await session.execute(
                text("""SELECT count(*) AS training_total,
                count(*) FILTER (WHERE status='completed') AS training_completed
                FROM app.runs WHERE owner_user_id=:user AND mode='training'"""),
                {"user": user_id},
            )
        )
        .mappings()
        .one()
    )
    exams = (
        (
            await session.execute(
                text("""SELECT a.id,a.level_id,l.title AS level_title,a.status,a.started_at,
                a.submitted_at,a.finalized_at,
                (SELECT g.score FROM app.grading_revisions g WHERE g.attempt_id=a.id
                   ORDER BY g.revision DESC LIMIT 1) AS score
                FROM app.exam_attempts a JOIN app.learning_levels l ON l.id=a.level_id
                WHERE a.owner_user_id=:user
                ORDER BY a.started_at DESC, a.id LIMIT :limit"""),
                {"user": user_id, "limit": EXAM_HISTORY_LIMIT},
            )
        )
        .mappings()
        .all()
    )
    return ProgressSummary(
        user_id=user["id"],
        display_name=user["display_name"],
        levels=[LevelProgress.model_validate(_level(row)) for row in level_rows],
        practice=PracticeSummary.model_validate(dict(practice)),
        written=WrittenSummary(submissions=int(written or 0)),
        runs=RunSummary.model_validate(dict(runs)),
        exams=[_exam(row) for row in exams],
    )


def _level(row: Any) -> dict[str, Any]:
    return {
        "level_id": row["id"],
        "ordinal": row["ordinal"],
        "title": row["title"],
        "unlocked": row["unlocked"],
        "lessons_total": row["lessons_total"],
        "lessons_completed": row["lessons_completed"],
        "exam_case_count": row["exam_case_count"],
        "passed_attempt_count": row["passed_attempt_count"],
    }


def _exam(row: Any) -> ExamHistoryItem:
    # Only finalized results carry a score; pending/needs_review never show 0.
    finalized = row["status"] in {"passed", "failed"} and row["score"] is not None
    return ExamHistoryItem(
        attempt_id=row["id"],
        level_id=row["level_id"],
        level_title=row["level_title"],
        status=row["status"],
        score=row["score"] if finalized else None,
        max_score=MAX_SCORE if finalized else None,
        started_at=row["started_at"],
        submitted_at=row["submitted_at"],
        finalized_at=row["finalized_at"],
    )


def _cell(value: object) -> str:
    """Render a CSV cell that spreadsheet apps cannot evaluate as a formula."""
    rendered = (
        "" if value is None else value.isoformat() if hasattr(value, "isoformat") else str(value)
    )
    if rendered[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + rendered
    return rendered


def to_csv(header: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(header)
    for row in rows:
        writer.writerow([_cell(value) for value in row])
    # BOM lets spreadsheet apps detect UTF-8 so Thai titles render correctly.
    return "﻿" + buffer.getvalue()


SUMMARY_CSV_HEADER = (
    "section",
    "level_ordinal",
    "level_title",
    "status",
    "score",
    "max_score",
    "lessons_completed",
    "lessons_total",
    "passed_attempts",
    "exam_cases",
    "started_at",
    "submitted_at",
    "finalized_at",
)


def summary_csv(summary: ProgressSummary) -> str:
    ordinals = {level.level_id: level.ordinal for level in summary.levels}
    rows: list[Sequence[object]] = []
    for level in summary.levels:
        rows.append(
            (
                "level",
                level.ordinal,
                level.title,
                "unlocked" if level.unlocked else "locked",
                None,
                None,
                level.lessons_completed,
                level.lessons_total,
                level.passed_attempt_count,
                level.exam_case_count,
                None,
                None,
                None,
            )
        )
    for exam in summary.exams:
        rows.append(
            (
                "exam",
                ordinals.get(exam.level_id),
                exam.level_title,
                exam.status,
                exam.score,
                exam.max_score,
                None,
                None,
                None,
                None,
                exam.started_at,
                exam.submitted_at,
                exam.finalized_at,
            )
        )
    return to_csv(SUMMARY_CSV_HEADER, rows)
