"""Learner progress history and CSV export (owner-scoped, allowlisted, formula-safe)."""

import asyncio
import csv
import io
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from test_exam_grading_fixes import (
    _configure_app,
    _enable_exam_grading,
    _evaluate,
    _learner,
    _query,
    _start_and_release,
    _submit_correct,
)
from test_exam_integration import prepare_exam

from app.learning.catalog import LEVEL_ID
from app.main import app
from app.progress.service import _cell, to_csv

FORBIDDEN_KEYS = {
    "case_id",
    "expected_severity",
    "expected_disposition",
    "expected_evidence_keys",
    "criteria",
    "feedback",
    "reason",
    "private_truth",
}


def _keys(value: object) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {key for item in value.values() for key in _keys(item)}
    if isinstance(value, list):
        return {key for item in value for key in _keys(item)}
    return set()


def test_csv_cells_cannot_become_spreadsheet_formulas() -> None:
    for raw in ["=1+1", "+cmd", "-2", "@SUM(A1)", "\tx", "\rx"]:
        assert _cell(raw).startswith("'")
    assert _cell("ระดับเริ่มต้น") == "ระดับเริ่มต้น"
    assert _cell(None) == ""
    rendered = to_csv(["a"], [['=HYPERLINK("x")']])
    assert rendered.startswith("﻿")
    assert list(csv.reader(io.StringIO(rendered.lstrip("﻿"))))[1] == ['\'=HYPERLINK("x")']


@pytest.mark.integration
def test_progress_requires_login(migrated, monkeypatch) -> None:
    monkeypatch.setattr("app.main.database_url", lambda role: migrated(role))
    with TestClient(app) as client:
        assert client.get("/api/v1/me/progress").status_code == 401
        assert client.get("/api/v1/me/progress/export").status_code == 401


@pytest.mark.integration
def test_learner_sees_own_history_without_answer_keys(migrated, monkeypatch) -> None:
    users, tokens = asyncio.run(prepare_exam(migrated))
    owner_id, other_token = users[0], tokens[1]
    workflow = _enable_exam_grading(migrated)
    _configure_app(migrated, monkeypatch, workflow)
    client, headers = _learner(tokens[0])
    with client as learner:
        empty = learner.get("/api/v1/me/progress")
        assert empty.status_code == 200, empty.text
        assert empty.headers["cache-control"] == "no-store"
        assert empty.json()["data"]["exams"] == []

        passed = _start_and_release(migrated, learner, headers)
        assert _submit_correct(migrated, learner, headers, passed).status_code == 200
        assert _evaluate(migrated) is True
        pending = _start_and_release(migrated, learner, headers)

        body = learner.get("/api/v1/me/progress").json()["data"]
        assert body["user_id"] == str(owner_id)
        assert not (_keys(body) & FORBIDDEN_KEYS)
        exams = {item["attempt_id"]: item for item in body["exams"]}
        assert exams[passed["id"]]["status"] == "passed"
        assert exams[passed["id"]]["max_score"] == 8
        assert 0 < exams[passed["id"]]["score"] <= 8
        # In-progress attempts never display a score (no misleading 0).
        assert exams[pending["id"]]["status"] == "in_progress"
        assert exams[pending["id"]]["score"] is None
        starter = next(level for level in body["levels"] if level["level_id"] == str(LEVEL_ID))
        assert starter["unlocked"] is True
        assert starter["lessons_completed"] == starter["lessons_total"] > 0
        assert starter["passed_attempt_count"] == 1

        export = learner.get("/api/v1/me/progress/export")
        assert export.status_code == 200
        assert export.headers["content-type"].startswith("text/csv")
        assert export.headers["cache-control"] == "no-store"
        assert "attachment;" in export.headers["content-disposition"]
        rows = list(csv.DictReader(io.StringIO(export.text.lstrip("﻿"))))
        exam_rows = [row for row in rows if row["section"] == "exam"]
        assert {row["status"] for row in exam_rows} == {"passed", "in_progress"}
        assert any(row["section"] == "level" for row in rows)
        assert "case_id" not in rows[0]

    # Another learner only ever sees their own (empty) history.
    other, _ = _learner(other_token)
    with other:
        mine = other.get("/api/v1/me/progress").json()["data"]
        assert mine["exams"] == []
        assert mine["user_id"] != str(owner_id)
        assert passed["id"] not in other.get("/api/v1/me/progress/export").text

    count = _query(
        migrated,
        "SELECT count(*) AS n FROM app.exam_attempts WHERE owner_user_id=:owner",
        {"owner": owner_id},
    )[0]["n"]
    assert count == 2


@pytest.mark.integration
def test_instructor_dashboard_is_assignment_scoped(migrated, monkeypatch) -> None:
    users, tokens = asyncio.run(prepare_exam(migrated))
    analyst_id, other_id = users[0], users[1]
    workflow = _enable_exam_grading(migrated)
    _configure_app(migrated, monkeypatch, workflow)
    learner_client, headers = _learner(tokens[0])
    with learner_client as learner:
        attempt = _start_and_release(migrated, learner, headers)
        # Option A path from the grading fixes: an attempt waiting for review.
        _query(
            migrated,
            """INSERT INTO app.quota_ledgers(id,scope_key,user_id,period_start,ai_request_count)
            VALUES (gen_random_uuid(),:scope,:owner,
              (clock_timestamp() AT TIME ZONE 'UTC')::date,20)""",
            {"scope": f"user:{analyst_id}", "owner": analyst_id},
        )
        assert _submit_correct(migrated, learner, headers, attempt).status_code == 200
        # Analysts cannot use Instructor routes.
        assert learner.get("/api/v1/admin/learners").status_code == 403
        assert learner.get("/api/v1/admin/learners/export").status_code == 403
        assert learner.get(f"/api/v1/admin/learners/{analyst_id}/progress").status_code == 403

    instructor_client, _ = _learner(tokens[2])
    with instructor_client as instructor:
        dashboard = instructor.get("/api/v1/admin/learners")
        assert dashboard.status_code == 200, dashboard.text
        assert dashboard.headers["cache-control"] == "no-store"
        data = dashboard.json()["data"]
        assert [item["user_id"] for item in data["learners"]] == [str(analyst_id)]
        row = data["learners"][0]
        assert row["exams_awaiting_review"] == 1 == data["needs_review_total"]
        assert row["lessons_completed"] >= 1 and row["highest_unlocked_ordinal"] == 1
        assert row["last_activity_at"] is not None
        assert not (_keys(data) & FORBIDDEN_KEYS)

        detail = instructor.get(f"/api/v1/admin/learners/{analyst_id}/progress")
        assert detail.status_code == 200, detail.text
        exam = detail.json()["data"]["exams"][0]
        assert exam["status"] == "needs_review" and exam["score"] is None
        assert not (_keys(detail.json()["data"]) & FORBIDDEN_KEYS)
        # Unassigned learner and unknown id look identical: 404.
        for learner_id in (other_id, uuid4()):
            assert (
                instructor.get(f"/api/v1/admin/learners/{learner_id}/progress").status_code == 404
            )

        export = instructor.get("/api/v1/admin/learners/export")
        assert export.status_code == 200
        assert export.headers["content-type"].startswith("text/csv")
        rows = list(csv.DictReader(io.StringIO(export.text.lstrip("﻿"))))
        assert [row["display_name"] for row in rows] == ["exam-analyst"]
        assert rows[0]["exams_awaiting_review"] == "1"

    # An Instructor with no assignments sees an empty dashboard, not other accounts.
    unassigned_client, _ = _learner(tokens[3])
    with unassigned_client as unassigned:
        empty = unassigned.get("/api/v1/admin/learners").json()["data"]
        assert empty == {"learners": [], "needs_review_total": 0}
        assert unassigned.get(f"/api/v1/admin/learners/{analyst_id}/progress").status_code == 404
