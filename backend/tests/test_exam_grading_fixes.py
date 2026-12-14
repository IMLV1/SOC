"""Regressions for the 14 Dec 2026 exam grading fixes (docs/bug-fix-plan-2026-12-14.md).

BUG-1: an evaluator handler failure settles the job instead of killing the process,
       and exhausted grading jobs move the attempt to needs_review.
BUG-2: an exhausted daily AI quota never blocks freezing an exam answer (option A).
BUG-3: the next level unlocks with >= and counts the same attempts as the UI.
"""

import asyncio
import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_exam_integration import prepare_exam

from app.auth import service as auth
from app.db.session import Database
from app.evaluation.__main__ import process_one as evaluate_one
from app.knowledge.dify_client import DifyConfig
from app.knowledge.dify_workflow import WorkflowReply
from app.learning.catalog import LEVEL_ID
from app.main import app
from app.worker.jobs import process_one as release_one

pytestmark = pytest.mark.integration


async def _owner_execute(migrated, sql: str, params: dict | None = None):
    owner = Database(migrated("migration_owner"))
    try:
        async with owner.sessions() as session, session.begin():
            result = await session.execute(text(sql), params or {})
            try:
                return result.mappings().all()
            except Exception:
                return None
    finally:
        await owner.close()


def _query(migrated, sql: str, params: dict | None = None):
    return asyncio.run(_owner_execute(migrated, sql, params))


def _enable_exam_grading(migrated) -> str:
    workflow = str(uuid4())
    _query(
        migrated,
        """UPDATE app.tutor_policy SET enabled=true,cost_bound_verified=true,
        exam_grade_enabled=true,workflow_id=:workflow,corpus_revision='test-approved',
        document_ids=CAST(:documents AS jsonb),chunk_hashes=CAST(:hashes AS jsonb),
        exam_grade_call_bound_usd=0.001 WHERE id=1""",
        {
            "workflow": workflow,
            "documents": json.dumps([str(uuid4())]),
            "hashes": json.dumps(["a" * 64]),
        },
    )
    return workflow


def _configure_app(migrated, monkeypatch, workflow: str, *, raises: Exception | None = None):
    monkeypatch.setattr("app.main.database_url", lambda role: migrated(role))
    monkeypatch.setenv("AUTH_ORIGINS", "http://testserver")
    monkeypatch.setenv("AUTH_COOKIE_SECURE", "false")
    monkeypatch.setattr(
        DifyConfig,
        "from_env",
        classmethod(lambda cls: cls("https://api.dify.ai/v1", Path("/unused"))),
    )

    async def fake_workflow(config, workflow_id, question, user, *, mode):
        assert workflow_id == workflow and mode == "exam_grade"
        if raises is not None:
            raise raises
        event_ids = [item["id"] for item in json.loads(question)["events"]]
        return WorkflowReply(
            {
                "answer": json.dumps(
                    {
                        "analysis_score": 2,
                        "reasoning_score": 1,
                        "analysis_feedback": "สรุปประเด็นหลักสอดคล้องกับหลักฐาน",
                        "reasoning_feedback": "เชื่อมเหตุผลกับ event ได้ดี",
                        "evidence_refs": [event_ids[0]],
                        "section_ids": [],
                    }
                ),
                "sources": [],
            },
            100,
            str(uuid4()),
        )

    monkeypatch.setattr("app.grading.exam_ai.run_workflow", fake_workflow)


def _start_and_release(migrated, learner, headers) -> dict:
    started = learner.post(
        f"/api/v1/learning/levels/{LEVEL_ID}/attempts",
        json={"expected_progress_version": 1},
        headers=headers | {"Idempotency-Key": str(uuid4())},
    )
    assert started.status_code == 201, started.text
    attempt = started.json()["data"]
    run_id = UUID(attempt["run_id"])

    async def release():
        owner = Database(migrated("migration_owner"))
        worker = Database(migrated("worker_runtime"))
        try:
            async with owner.sessions() as session, session.begin():
                await session.execute(
                    text("""UPDATE app.runs SET resumed_at=clock_timestamp()-interval '60 seconds'
                    WHERE id=:run"""),
                    {"run": run_id},
                )
            for _ in range(5):
                if not await release_one(worker, "grading-fix-release"):
                    break
        finally:
            await owner.close()
            await worker.close()

    asyncio.run(release())
    return attempt


def _submit_correct(migrated, learner, headers, attempt: dict):
    truth = _query(
        migrated,
        """SELECT t.expected_evidence_keys,t.expected_severity,t.expected_disposition
        FROM app.exam_attempts a JOIN private.exam_case_truths t ON t.case_id=a.case_id
        WHERE a.id=:attempt ORDER BY t.version DESC LIMIT 1""",
        {"attempt": attempt["id"]},
    )[0]
    events = _query(
        migrated,
        "SELECT id,fixture_event_key FROM app.events WHERE run_id=:run",
        {"run": attempt["run_id"]},
    )
    expected = set(truth["expected_evidence_keys"])
    evidence = [str(row["id"]) for row in events if row["fixture_event_key"] in expected]
    assert evidence
    return learner.post(
        f"/api/v1/exam/attempts/{attempt['id']}/submit",
        json={
            "expected_version": attempt["version"],
            "evidence_event_ids": evidence,
            "severity": truth["expected_severity"],
            "disposition": truth["expected_disposition"],
            "reason": "ตอบ 401 จึงยังยืนยัน login สำเร็จไม่ได้ ควรตรวจ event ถัดไป",
        },
        headers=headers | {"Idempotency-Key": str(uuid4())},
    )


def _evaluate(migrated) -> bool:
    async def run():
        evaluator = Database(migrated("evaluator_runtime"))
        try:
            return await evaluate_one(evaluator, f"grading-fix-{uuid4()}")
        finally:
            await evaluator.close()

    return asyncio.run(run())


def _learner(analyst_token):
    client = TestClient(app, headers={"Origin": "http://testserver"})
    client.cookies.set(auth.SESSION, analyst_token)
    return client, {"X-CSRF-Token": auth.csrf(analyst_token)}


def test_exhausted_ai_quota_still_freezes_exam_answer_for_review(migrated, monkeypatch):
    users, tokens = asyncio.run(prepare_exam(migrated))
    owner_id = users[0]
    workflow = _enable_exam_grading(migrated)
    _configure_app(migrated, monkeypatch, workflow)
    client, headers = _learner(tokens[0])
    with client as learner:
        attempt = _start_and_release(migrated, learner, headers)
        quota = _query(
            migrated,
            "SELECT daily_ai_requests FROM app.user_quotas WHERE user_id=:owner",
            {"owner": owner_id},
        )[0]["daily_ai_requests"]
        # The learner already spent today's logical AI requests on tutor/practice.
        _query(
            migrated,
            """INSERT INTO app.quota_ledgers(id,scope_key,user_id,period_start,ai_request_count)
            VALUES (:id,:scope,:owner,(clock_timestamp() AT TIME ZONE 'UTC')::date,:count)""",
            {"id": uuid4(), "scope": f"user:{owner_id}", "owner": owner_id, "count": quota},
        )
        system_before = _query(
            migrated,
            """SELECT coalesce(sum(ai_request_count),0) AS total FROM app.quota_ledgers
            WHERE scope_key='system'""",
        )[0]["total"]

        submitted = _submit_correct(migrated, learner, headers, attempt)
        assert submitted.status_code == 200, submitted.text
        assert submitted.json()["data"]["status"] == "needs_review"

        state = _query(
            migrated,
            """SELECT a.status,g.status AS grade_status,g.error_code,g.usage_status,
              g.dispatch_started_at IS NULL AS never_dispatched,
              EXISTS(SELECT 1 FROM app.exam_answers x WHERE x.attempt_id=a.id) AS frozen,
              (SELECT count(*) FROM app.jobs j WHERE j.type='exam_grade'
                 AND j.payload->>'attempt_id'=CAST(a.id AS text)) AS jobs
            FROM app.exam_attempts a JOIN app.exam_ai_grades g ON g.attempt_id=a.id
            WHERE a.id=:attempt""",
            {"attempt": attempt["id"]},
        )[0]
        assert dict(state) == {
            "status": "needs_review",
            "grade_status": "needs_review",
            "error_code": "AI_QUOTA_EXCEEDED",
            "usage_status": "released",
            "never_dispatched": True,
            "frozen": True,
            "jobs": 0,
        }
        ledgers = _query(
            migrated,
            """SELECT scope_key,ai_request_count FROM app.quota_ledgers
            WHERE scope_key IN ('system',:user)""",
            {"user": f"user:{owner_id}"},
        )
        counts = {row["scope_key"]: row["ai_request_count"] for row in ledgers}
        assert counts[f"user:{owner_id}"] == quota
        assert sum(v for k, v in counts.items() if k == "system") == system_before

        result = learner.get(f"/api/v1/exam/attempts/{attempt['id']}/result")
        assert result.status_code == 200, result.text
        assert result.json()["data"]["status"] == "needs_review"


def test_evaluator_survives_handler_failure_and_retries_job(migrated, monkeypatch):
    users, tokens = asyncio.run(prepare_exam(migrated))
    workflow = _enable_exam_grading(migrated)
    _configure_app(migrated, monkeypatch, workflow)
    client, headers = _learner(tokens[0])
    with client as learner:
        attempt = _start_and_release(migrated, learner, headers)
        assert _submit_correct(migrated, learner, headers, attempt).status_code == 200

    async def explode(database, job):
        raise RuntimeError("unexpected handler failure")

    monkeypatch.setattr("app.evaluation.__main__.process_exam_grade", explode)
    # Before the fix this raised out of process_one and the evaluator exited.
    assert _evaluate(migrated) is True
    job = _query(
        migrated,
        """SELECT status,attempts,last_error,lease_token FROM app.jobs
        WHERE type='exam_grade' AND payload->>'attempt_id'=:attempt""",
        {"attempt": attempt["id"]},
    )[0]
    assert (job["status"], job["attempts"], job["last_error"], job["lease_token"]) == (
        "queued",
        1,
        "RuntimeError",
        None,
    )
    status = _query(
        migrated, "SELECT status FROM app.exam_attempts WHERE id=:id", {"id": attempt["id"]}
    )[0]["status"]
    assert status == "submitted"


@pytest.mark.parametrize("job_state", ["running_exhausted", "failed_by_worker"])
def test_exhausted_grading_job_moves_attempt_to_needs_review(migrated, monkeypatch, job_state):
    users, tokens = asyncio.run(prepare_exam(migrated))
    workflow = _enable_exam_grading(migrated)
    _configure_app(migrated, monkeypatch, workflow)
    client, headers = _learner(tokens[0])
    with client as learner:
        attempt = _start_and_release(migrated, learner, headers)
        assert _submit_correct(migrated, learner, headers, attempt).status_code == 200
        if job_state == "running_exhausted":
            # Three evaluator crashes left the lease expired at the retry limit.
            _query(
                migrated,
                """UPDATE app.jobs SET status='running',attempts=3,lease_token=gen_random_uuid(),
                lease_expires_at=clock_timestamp()-interval '1 second'
                WHERE type='exam_grade' AND payload->>'attempt_id'=:attempt""",
                {"attempt": attempt["id"]},
            )
        else:
            # The runner's LEASE_EXHAUSTED sweep already marked the job failed.
            _query(
                migrated,
                """UPDATE app.jobs SET status='failed',attempts=3,last_error='LEASE_EXHAUSTED',
                finished_at=clock_timestamp()
                WHERE type='exam_grade' AND payload->>'attempt_id'=:attempt""",
                {"attempt": attempt["id"]},
            )

        assert _evaluate(migrated) is False  # nothing claimable; recovery still ran
        state = _query(
            migrated,
            """SELECT a.status,g.status AS grade_status,g.error_code,g.usage_status,j.status AS job,
              (SELECT count(*) FROM app.grading_revisions r WHERE r.attempt_id=a.id) AS revisions
            FROM app.exam_attempts a JOIN app.exam_ai_grades g ON g.attempt_id=a.id
            JOIN app.jobs j ON j.type='exam_grade' AND j.payload->>'attempt_id'=CAST(a.id AS text)
            WHERE a.id=:attempt""",
            {"attempt": attempt["id"]},
        )[0]
        assert dict(state) == {
            "status": "needs_review",
            "grade_status": "needs_review",
            "error_code": "EXAM_GRADE_JOB_EXHAUSTED",
            "usage_status": "released",
            "job": "failed",
            "revisions": 0,
        }
        # The learner is no longer locked out by an active exam.
        path = learner.get("/api/v1/me/learning-path")
        assert path.status_code == 200, path.text
        # Recovery is idempotent.
        assert _evaluate(migrated) is False
        assert (
            _query(
                migrated,
                """SELECT count(*) AS n FROM app.audit_logs WHERE entity_id=:attempt
                AND reason='EXAM_GRADE_JOB_EXHAUSTED'""",
                {"attempt": attempt["id"]},
            )[0]["n"]
            == 1
        )


def test_next_level_unlocks_when_passes_exceed_shrunken_case_bank(migrated, monkeypatch):
    users, tokens = asyncio.run(prepare_exam(migrated))
    owner_id = users[0]
    workflow = _enable_exam_grading(migrated)
    _configure_app(migrated, monkeypatch, workflow)
    client, headers = _learner(tokens[0])
    with client as learner:
        first = _start_and_release(migrated, learner, headers)
        assert _submit_correct(migrated, learner, headers, first).status_code == 200
        assert _evaluate(migrated) is True
        assert (
            learner.get(f"/api/v1/exam/attempts/{first['id']}/result").json()["data"]["status"]
            == "passed"
        )
        unlocks = "SELECT count(*) AS n FROM app.level_unlocks WHERE user_id=:owner"
        assert _query(migrated, unlocks, {"owner": owner_id})[0]["n"] == 0

        # Operator shrinks the bank to the one case already passed: 1 pass, 1 case.
        case_id = _query(
            migrated, "SELECT case_id FROM app.exam_attempts WHERE id=:id", {"id": first["id"]}
        )[0]["case_id"]
        _query(
            migrated,
            "UPDATE app.exam_cases SET enabled=(id=:case) WHERE level_id=:level",
            {"case": case_id, "level": LEVEL_ID},
        )

        second = _start_and_release(migrated, learner, headers)
        assert _submit_correct(migrated, learner, headers, second).status_code == 200
        assert _evaluate(migrated) is True
        # Two passes on a one-case bank: `==` skipped this; `>=` unlocks.
        assert _query(migrated, unlocks, {"owner": owner_id})[0]["n"] == 1

        statuses = learner.get("/api/v1/me/learning-path").json()["data"]["level_statuses"]
        starter = next(item for item in statuses if item["level_id"] == str(LEVEL_ID))
        assert starter["exam_case_count"] == 1
        assert starter["passed_case_count"] == 2
        assert all(item["unlocked"] for item in statuses)
