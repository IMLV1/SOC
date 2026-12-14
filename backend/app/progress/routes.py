"""Learner progress history and export. Draft contract: hidden from approved OpenAPI."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import service as auth
from app.http_models import ErrorEnvelope, Meta
from app.progress.models import DashboardData, DashboardEnvelope, ProgressEnvelope
from app.progress.service import (
    build_summary,
    dashboard_csv,
    is_assigned,
    learner_overviews,
    summary_csv,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["Progress"],
    include_in_schema=False,
    responses={status: {"model": ErrorEnvelope} for status in (401, 403, 404, 422)},
)

NO_STORE = {"Cache-Control": "no-store", "Vary": "Cookie"}


def _meta(request: Request) -> Meta:
    return Meta(request_id=request.state.request_id)


@router.get("/me/progress", response_model=ProgressEnvelope)
async def my_progress(request: Request, response: Response) -> ProgressEnvelope:
    """The signed-in user's own lessons, practice, runs and exam history (no answer keys)."""
    async with auth.database(request).sessions() as session:
        user = await auth.require_user(session, request)
        summary = await build_summary(session, user["id"])
    response.headers.update(NO_STORE)
    return ProgressEnvelope(data=summary, meta=_meta(request))


@router.get("/me/progress/export")
async def export_my_progress(request: Request) -> Response:
    """Download the same allowlisted summary as CSV (spreadsheet-formula safe)."""
    async with auth.database(request).sessions() as session:
        user = await auth.require_user(session, request)
        summary = await build_summary(session, user["id"])
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    return Response(
        content=summary_csv(summary),
        media_type="text/csv; charset=utf-8",
        headers=NO_STORE
        | {"Content-Disposition": f'attachment; filename="soc-progress-{stamp}.csv"'},
    )


async def _require_instructor(session: AsyncSession, request: Request) -> Any:
    user = await auth.require_user(session, request)
    if user["role"] != "instructor":
        raise auth.AuthError(403, "FORBIDDEN")
    return user


@router.get("/admin/learners", response_model=DashboardEnvelope)
async def instructor_dashboard(request: Request, response: Response) -> DashboardEnvelope:
    """Progress overview of analysts assigned to the signed-in Instructor only."""
    async with auth.database(request).sessions() as session:
        user = await _require_instructor(session, request)
        learners = await learner_overviews(session, user["id"])
    response.headers.update(NO_STORE)
    return DashboardEnvelope(
        data=DashboardData(
            learners=learners,
            needs_review_total=sum(item.exams_awaiting_review for item in learners),
        ),
        meta=_meta(request),
    )


@router.get("/admin/learners/export")
async def export_instructor_dashboard(request: Request) -> Response:
    async with auth.database(request).sessions() as session:
        user = await _require_instructor(session, request)
        learners = await learner_overviews(session, user["id"])
    stamp = datetime.now(UTC).strftime("%Y%m%d")
    return Response(
        content=dashboard_csv(learners),
        media_type="text/csv; charset=utf-8",
        headers=NO_STORE
        | {"Content-Disposition": f'attachment; filename="soc-learners-{stamp}.csv"'},
    )


@router.get("/admin/learners/{learner_id}/progress", response_model=ProgressEnvelope)
async def instructor_learner_progress(
    learner_id: UUID, request: Request, response: Response
) -> ProgressEnvelope:
    """Same allowlisted summary the learner sees; unassigned or unknown learners are 404."""
    async with auth.database(request).sessions() as session:
        user = await _require_instructor(session, request)
        if not await is_assigned(session, user["id"], learner_id):
            raise auth.AuthError(404, "NOT_FOUND")
        summary = await build_summary(session, learner_id)
    response.headers.update(NO_STORE)
    return ProgressEnvelope(data=summary, meta=_meta(request))
