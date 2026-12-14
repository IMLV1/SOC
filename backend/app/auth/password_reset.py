"""Password reset through Supabase Auth recovery links (user decision 14 Dec 2026).

Policy:
- Supabase sends the email and owns token lifetime and send limits for the project.
- The request response is identical whether or not the email has an account.
- Confirm requires a Supabase *recovery* session for an active SOC user that already
  has an email/password identity; Google-only accounts cannot gain a password here.
- On success every Supabase session and every SOC session of that user is revoked and
  the browser is not signed in.
- With AUTH_PROVIDER=local (CI/compose) the feature is reported unavailable (503).
"""

import base64
import json
import os
import re
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field
from sqlalchemy import text

from app.auth import service as auth
from app.auth import supabase_provider as provider
from app.auth.models import LoginInput
from app.http_models import ErrorEnvelope
from app.input_validation import InputModel

router = APIRouter(
    prefix="/api/v1/auth/password-reset",
    tags=["Auth"],
    include_in_schema=False,
    responses={status: {"model": ErrorEnvelope} for status in (400, 403, 422, 429, 503)},
)

GENERIC_REQUEST_MESSAGE = "หากอีเมลนี้มีบัญชีที่รองรับ ระบบจะส่งลิงก์ตั้งรหัสผ่านใหม่ให้"


class ResetRequestInput(InputModel):
    email: str = Field(max_length=254)

    _normalize = LoginInput.__pydantic_decorators__.field_validators["email_format"]

    def model_post_init(self, __context: Any) -> None:
        normalized = self.email.strip().lower()
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", normalized):
            raise ValueError("Invalid email")
        object.__setattr__(self, "email", normalized)


class ResetConfirmInput(InputModel):
    access_token: str = Field(min_length=1, max_length=16000)
    refresh_token: str = Field(min_length=1, max_length=4096)
    # Same policy as registration (SRS 22 Oct 2026: 6–12 characters).
    password: str = Field(min_length=6, max_length=12)


def redirect_url() -> str:
    """Canonical reset page from server config; never derived from Host or the client."""
    url = os.getenv("PASSWORD_RESET_REDIRECT_URL", "")
    if not re.fullmatch(
        r"(https://[A-Za-z0-9.-]+(:\d+)?|http://(127\.0\.0\.1|localhost)(:\d+)?)/reset-password",
        url,
    ):
        raise auth.AuthError(503, "PASSWORD_RESET_UNAVAILABLE")
    return url


def available() -> None:
    if not provider.enabled():
        raise auth.AuthError(503, "PASSWORD_RESET_UNAVAILABLE")
    provider.configuration()
    redirect_url()


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"


@router.post("/request", status_code=202)
async def request_reset(body: ResetRequestInput, request: Request) -> JSONResponse:
    available()
    await auth.rate_limit(request, "password_reset_request", body.email)
    async with auth.database(request).sessions() as session, session.begin():
        await auth.csrf_check(session, request)
        await auth.consume_challenge(session, request)
    # Supabase answers the same way for unknown emails; only outage/limits surface.
    await provider.call(
        "POST",
        "/recover?" + urlencode({"redirect_to": redirect_url()}),
        payload={"email": body.email},
    )
    response = JSONResponse(
        status_code=202,
        content={
            "data": {"status": "requested", "message": GENERIC_REQUEST_MESSAGE},
            "meta": {"request_id": request.state.request_id},
        },
    )
    _no_store(response)
    return response


def _amr_methods(token: str) -> set[str]:
    """Read amr only after provider.verify() validated the token remotely."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return {
            str(item.get("method"))
            for item in claims.get("amr") or []
            if isinstance(item, dict)
        }
    except (IndexError, ValueError, TypeError, AttributeError):
        return set()


@router.post("/confirm", status_code=204)
async def confirm_reset(body: ResetConfirmInput, request: Request) -> Response:
    available()
    await auth.rate_limit(request, "password_reset_confirm")
    async with auth.database(request).sessions() as session, session.begin():
        await auth.csrf_check(session, request)
        await auth.consume_challenge(session, request)
    tokens = {"access_token": body.access_token, "refresh_token": body.refresh_token}
    try:
        identity = await provider.verify(tokens)
    except auth.AuthError:
        raise auth.AuthError(400, "RESET_LINK_INVALID") from None
    if "recovery" not in _amr_methods(body.access_token):
        raise auth.AuthError(400, "RESET_LINK_INVALID")
    user = await provider.call("GET", "/user", token=body.access_token)
    providers = {
        str(item.get("provider"))
        for item in user.get("identities") or []
        if isinstance(item, dict)
    }
    async with auth.database(request).sessions() as session:
        owner = await session.scalar(
            text("""SELECT u.id FROM app.supabase_identities i
               JOIN app.users u ON u.id=i.user_id AND u.status='active'
               WHERE i.subject=:subject"""),
            {"subject": identity.subject},
        )
    # Same answer for unknown, disabled and Google-only accounts: no enumeration,
    # and no new password sign-in path for an account that never had one.
    if owner is None or "email" not in providers:
        raise auth.AuthError(400, "RESET_LINK_INVALID")
    await provider.call(
        "PUT", "/user", payload={"password": body.password}, token=body.access_token
    )
    async with auth.database(request).sessions() as session, session.begin():
        await session.execute(
            text("SELECT id FROM app.users WHERE id=:user FOR UPDATE"), {"user": owner}
        )
        await session.execute(
            text("""UPDATE app.supabase_sessions SET encrypted_tokens=''
               WHERE session_id IN (SELECT id FROM app.auth_sessions WHERE user_id=:user)"""),
            {"user": owner},
        )
        await session.execute(
            text("""UPDATE app.auth_sessions SET revoked_at=now()
               WHERE user_id=:user AND revoked_at IS NULL"""),
            {"user": owner},
        )
        await auth.audit(session, "auth.password_reset", owner, request)
    # Revoke every provider refresh token too. The password already changed, so a
    # provider outage here must not hide success; SOC sessions are already revoked.
    try:
        await provider.call("POST", "/logout?scope=global", token=body.access_token)
    except auth.AuthError:
        pass
    response = Response(status_code=204)
    _no_store(response)
    auth.clear_cookie(response, auth.SESSION)
    auth.clear_cookie(response, auth.CHALLENGE)
    return response
