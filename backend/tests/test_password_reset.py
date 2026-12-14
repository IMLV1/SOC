"""Supabase-backed password reset on real PostgreSQL with fake Auth HTTP (no email sent)."""

import asyncio
import base64
import json
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_auth import clients as clients
from test_auth import csrf
from test_database import sql
from test_supabase_auth_integration import login
from test_supabase_auth_integration import supabase as supabase

from app.auth import supabase_provider as provider
from app.main import app

pytestmark = pytest.mark.integration

REDIRECT = "http://127.0.0.1:3000/reset-password"


def _jwt(methods: list[str]) -> str:
    def part(value: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip("=")

    return ".".join([part({"alg": "none"}), part({"amr": [{"method": m} for m in methods]}), "sig"])


@pytest.fixture
def reset(supabase, monkeypatch):
    client, url, _ = supabase
    monkeypatch.setenv("PASSWORD_RESET_REDIRECT_URL", REDIRECT)
    assert login(client).status_code == 200  # creates the mapped SOC user
    state = {"providers": ["email"], "calls": []}
    original_verify = provider.verify

    async def call(method, path, **kwargs):
        state["calls"].append((method, path, kwargs.get("payload")))
        if method == "GET" and path == "/user":
            return {"identities": [{"provider": name} for name in state["providers"]]}
        if path.startswith("/token"):
            return {"access_token": "test-access", "refresh_token": "test-refresh"}
        return {}

    monkeypatch.setattr(provider, "call", call)
    return client, url, state, original_verify


def confirm(client, *, methods=("recovery",), password="New1234"):
    return client.post(
        "/api/v1/auth/password-reset/confirm",
        headers=csrf(client),
        json={
            "access_token": _jwt(list(methods)),
            "refresh_token": "recovery-refresh",
            "password": password,
        },
    )


def test_request_is_generic_and_uses_server_redirect(reset):
    client, _, state, _ = reset
    response = client.post(
        "/api/v1/auth/password-reset/request",
        headers=csrf(client) | {"Host": "evil.test"},
        json={"email": "  Cloud@Example.test "},
    )
    assert response.status_code == 202, response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    data = response.json()["data"]
    assert data["status"] == "requested" and "หากอีเมลนี้มีบัญชี" in data["message"]
    method, path, payload = state["calls"][-1]
    assert (method, payload) == ("POST", {"email": "cloud@example.test"})
    assert urlsplit(path).path == "/recover"
    assert parse_qs(urlsplit(path).query)["redirect_to"] == [REDIRECT]
    # Unknown email gets exactly the same answer (Supabase does not reveal it either).
    unknown = client.post(
        "/api/v1/auth/password-reset/request",
        headers=csrf(client),
        json={"email": "nobody@example.test"},
    )
    assert unknown.status_code == 202 and unknown.json()["data"] == data


def test_request_rejects_bad_origin_and_is_rate_limited(reset):
    client, _, state, _ = reset
    before = len(state["calls"])
    bad = client.post(
        "/api/v1/auth/password-reset/request",
        headers={"Origin": "https://evil.test"},
        json={"email": "cloud@example.test"},
    )
    assert bad.status_code == 403
    assert len(state["calls"]) == before
    codes = [
        client.post(
            "/api/v1/auth/password-reset/request",
            headers=csrf(client),
            json={"email": "spam@example.test"},
        ).status_code
        for _ in range(4)
    ]
    # bad-origin attempt already consumed one slot in this minute's IP bucket.
    assert codes.count(429) >= 1 and codes[0] == 202


def test_confirm_changes_password_and_revokes_every_session(reset):
    client, url, state, _ = reset
    # Two signed-in "devices": keep the first cookie, then sign in again.
    first_device = client.cookies.get(auth.SESSION)
    assert login(client).status_code == 200
    second_device = client.cookies.get(auth.SESSION)
    assert first_device and second_device and first_device != second_device
    response = confirm(client)
    assert response.status_code == 204, response.text
    assert response.headers["referrer-policy"] == "no-referrer"
    assert ("PUT", "/user", {"password": "New1234"}) in state["calls"]
    assert ("POST", "/logout?scope=global", None) in state["calls"]
    # Not auto-signed-in, and every device is signed out.
    for cookie in (first_device, second_device):
        client.cookies.set(auth.SESSION, cookie)
        assert client.get("/api/v1/auth/session").status_code == 401
    rows = asyncio.run(
        sql(
            url("migration_owner"),
            """SELECT count(*) FILTER (WHERE revoked_at IS NULL),
               (SELECT count(*) FROM app.audit_logs WHERE action='auth.password_reset'),
               (SELECT count(*) FROM app.supabase_sessions WHERE encrypted_tokens<>'')
               FROM app.auth_sessions""",
        )
    )
    assert tuple(rows[0]) == (0, 1, 0)


@pytest.mark.parametrize(
    ("case", "methods", "providers"),
    [
        ("normal session token", ("password",), ["email"]),
        ("google-only account", ("recovery",), ["google"]),
    ],
)
def test_confirm_refuses_without_changing_anything(reset, case, methods, providers):
    client, url, state, _ = reset
    state["providers"] = providers
    response = confirm(client, methods=methods)
    assert response.status_code == 400, case
    assert response.json()["error"]["code"] == "RESET_LINK_INVALID"
    assert not any(method == "PUT" for method, _, _ in state["calls"])
    assert client.get("/api/v1/auth/session").status_code == 200


def test_confirm_rejects_unmapped_subject_and_bad_password(reset, monkeypatch):
    client, _, state, _ = reset

    async def stranger(tokens):
        # A valid Supabase user that has no SOC account mapping.
        return provider.Identity(uuid4(), uuid4(), "x@example.test", "X", 9999999999)

    monkeypatch.setattr(provider, "verify", stranger)
    assert confirm(client).status_code == 400
    for password in ("short", "x" * 13):
        assert confirm(client, password=password).status_code == 422
    assert not any(method == "PUT" for method, _, _ in state["calls"])


def test_reset_unavailable_without_supabase_or_redirect(clients, monkeypatch):
    client, _ = clients
    for path, body in (
        ("request", {"email": "a@example.test"}),
        ("confirm", {"access_token": "a", "refresh_token": "b", "password": "Pass123"}),
    ):
        response = client.post(
            f"/api/v1/auth/password-reset/{path}", headers=csrf(client), json=body
        )
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "PASSWORD_RESET_UNAVAILABLE"
