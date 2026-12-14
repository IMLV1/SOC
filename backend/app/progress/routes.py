"""Learner progress history and export. Draft contract: hidden from approved OpenAPI."""

from datetime import UTC, datetime

from fastapi import APIRouter, Request
from fastapi.responses import Response

from app.auth import service as auth
from app.http_models import ErrorEnvelope, Meta
from app.progress.models import ProgressEnvelope
from app.progress.service import build_summary, summary_csv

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
