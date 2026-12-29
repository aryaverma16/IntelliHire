from datetime import datetime, timedelta, timezone

import pytest

from backend.app.models import (
    Application,
    Job,
    AssessmentSubmission,
)
from backend.app.schemas import GeneratedAssessment
from backend.app.interview_scheduling import (
    create_interview_schedule,
)
from backend.app.written_assessment import (
    store_written_assessment,
)
from conftest import register_user, login_user


CHECKS = {"consent": True, "camera": True, "microphone": True}


@pytest.fixture
def exam_context(client, db_session):
    recruiter = register_user(client, role="recruiter")
    candidate = register_user(client)
    outsider = register_user(client)

    job = Job(
        recruiter_id=recruiter["id"],
        title="AI Engineer",
        description="Python and machine learning",
    )
    db_session.add(job)
    db_session.flush()

    application = Application(
        job_id=job.id,
        candidate_id=candidate["id"],
        status="interview_scheduled",
    )
    db_session.add(application)
    db_session.flush()

    schedule = create_interview_schedule(
        db_session,
        application.id,
        datetime.now(timezone.utc) + timedelta(days=1),
    )

    schedule.status = "accepted"
    schedule.scheduled_at = (
        datetime.now(timezone.utc) - timedelta(minutes=1)
    )
    db_session.flush()

    questions = [
        {
            "question_type": "mcq",
            "question_text": f"Mock MCQ {i + 1}?",
            "options": ["A", "B", "C", "D"],
            "correct_answer": "A",
            "marks": 1,
        }
        for i in range(10)
    ]

    questions.extend([
        {
            "question_type": "short_answer",
            "question_text": f"Mock short answer {i + 1}?",
            "correct_answer": "Expected answer",
            "grading_criteria": "Award marks for accuracy.",
            "marks": 2,
        }
        for i in range(5)
    ])

    assessment = store_written_assessment(
        db_session,
        schedule.id,
        GeneratedAssessment.model_validate(
            {"questions": questions}
        ),
    )

    context = {
        "path": (
            f"/applications/{application.id}"
            f"/interview-schedule/{schedule.id}/assessment"
        ),
        "assessment_id": assessment.id,
        "question_id": assessment.questions[0].id,
        "short_id": assessment.questions[10].id,
        "schedule": schedule,
    }

    db_session.commit()

    for name, user in [
        ("headers", candidate),
        ("outsider", outsider),
        ("recruiter", recruiter),
    ]:
        token = login_user(client, user["email"])
        context[name] = {
            "Authorization": f"Bearer {token}"
        }

    return context


def test_submission_lifecycle(
    client, db_session, exam_context
):
    ctx = exam_context
    path = ctx["path"]
    headers = ctx["headers"]

    # Start assessment
    response = client.post(
        path + "/start", json=CHECKS, headers=headers
    )
    assert response.status_code == 200, response.text
    submission_id = response.json()["id"]
    assert response.json()["status"] == "in_progress"

    # Repeated start must not create another attempt
    repeated = client.post(
        path + "/start", json=CHECKS, headers=headers
    )
    assert repeated.status_code == 200
    assert repeated.json()["id"] == submission_id

    # Save MCQ and short answer
    response = client.put(
        path + "/answers",
        headers=headers,
        json={
            "answers": [
                {
                    "question_id": ctx["question_id"],
                    "answer_text": "A",
                },
                {
                    "question_id": ctx["short_id"],
                    "answer_text": "My explanation",
                },
            ]
        },
    )
    assert response.status_code == 200, response.text
    assert len(response.json()["answers"]) == 2

    # Update only one answer
    response = client.put(
        path + "/answers",
        headers=headers,
        json={
            "answers": [{
                "question_id": ctx["question_id"],
                "answer_text": "B",
            }]
        },
    )
    assert response.status_code == 200

    # Retrieve permanently saved answers
    response = client.get(
        path + "/submission", headers=headers
    )
    assert response.status_code == 200

    answers = {
        item["question_id"]: item["answer_text"]
        for item in response.json()["answers"]
    }

    assert answers[ctx["question_id"]] == "B"
    assert answers[ctx["short_id"]] == "My explanation"

    # Submit assessment
    response = client.post(
        path + "/submit", headers=headers
    )
    assert response.status_code == 200
    assert response.json()["status"] == "submitted"
    assert response.json()["submitted_at"] is not None

    # Repeated submission remains idempotent
    repeated = client.post(
        path + "/submit", headers=headers
    )
    assert repeated.status_code == 200
    assert repeated.json()["id"] == submission_id
    assert (
        repeated.json()["submitted_at"]
        == response.json()["submitted_at"]
    )

    # Reject modifications after submission
    response = client.put(
        path + "/answers",
        headers=headers,
        json={
            "answers": [{
                "question_id": ctx["question_id"],
                "answer_text": "C",
            }]
        },
    )
    assert response.status_code == 409

    db_session.expire_all()

    assert db_session.query(AssessmentSubmission).filter(
        AssessmentSubmission.assessment_id
        == ctx["assessment_id"]
    ).count() == 1


def test_submission_security(
    client, exam_context
):
    ctx = exam_context
    path = ctx["path"]
    headers = ctx["headers"]

    assert client.post(
        path + "/start"
    ).status_code == 401

    for method, suffix in [
        ("POST", "/start"),
        ("GET", "/submission"),
        ("PUT", "/answers"),
        ("POST", "/submit"),
    ]:
        kwargs = {}

        if suffix == "/start":
            kwargs["json"] = CHECKS
        if method == "PUT":
            kwargs["json"] = {"answers": []}

        assert client.request(
            method,
            path + suffix,
            headers=ctx["outsider"],
            **kwargs,
        ).status_code == 404

        assert client.request(
            method,
            path + suffix,
            headers=ctx["recruiter"],
            **kwargs,
        ).status_code == 403

    assert client.post(
        path + "/start", json=CHECKS, headers=headers
    ).status_code == 200

    invalid_payloads = [
        # Invalid question
        {
            "answers": [{
                "question_id": 999999999,
                "answer_text": "A",
            }]
        },

        # Invalid MCQ option
        {
            "answers": [{
                "question_id": ctx["question_id"],
                "answer_text": "Invalid option",
            }]
        },

        # Duplicate question
        {
            "answers": [
                {
                    "question_id": ctx["question_id"],
                    "answer_text": "A",
                },
                {
                    "question_id": ctx["question_id"],
                    "answer_text": "B",
                },
            ]
        },

        # Attempt to manipulate marks
        {
            "answers": [{
                "question_id": ctx["question_id"],
                "answer_text": "A",
                "awarded_marks": 100,
            }]
        },

        # Valid answer followed by invalid answer
        {
            "answers": [
                {
                    "question_id": ctx["question_id"],
                    "answer_text": "A",
                },
                {
                    "question_id": ctx["short_id"],
                    "answer_text": "x" * 4001,
                },
            ]
        },

        # Test transaction rollback
        {
            "answers": [
                {
                    "question_id": ctx["question_id"],
                    "answer_text": "A",
                },
                {
                    "question_id": 999999999,
                    "answer_text": "B",
                },
            ]
        },
    ]

    for payload in invalid_payloads:
        response = client.put(
            path + "/answers",
            headers=headers,
            json=payload,
        )

        assert response.status_code == 422, response.text

        saved = client.get(
            path + "/submission",
            headers=headers,
        )

        assert saved.status_code == 200
        assert saved.json()["answers"] == []

def test_assessment_deadline(
    client, db_session, exam_context
):
    ctx = exam_context
    path = ctx["path"]
    headers = ctx["headers"]
    schedule = ctx["schedule"]

    # Move examination into the future
    schedule.scheduled_at = (
        datetime.now(timezone.utc)
        + timedelta(minutes=10)
    )
    db_session.commit()

    # Reject early examination attempts
    assert client.post(
        path + "/start", json=CHECKS,
        headers=headers,
    ).status_code == 403

    # Open examination window
    schedule.scheduled_at = (
        datetime.now(timezone.utc)
        - timedelta(minutes=1)
    )
    db_session.commit()

    assert client.post(
        path + "/start", json=CHECKS,
        headers=headers,
    ).status_code == 200

    payload = {
        "answers": [{
            "question_id": ctx["question_id"],
            "answer_text": "A",
        }]
    }

    assert client.put(
        path + "/answers",
        headers=headers,
        json=payload,
    ).status_code == 200

    # Expire examination window
    schedule.scheduled_at = (
        datetime.now(timezone.utc)
        - timedelta(
            minutes=schedule.duration_minutes + 1
        )
    )
    db_session.commit()

    # Reject late answer modifications
    payload["answers"][0]["answer_text"] = "B"

    assert client.put(
        path + "/answers",
        headers=headers,
        json=payload,
    ).status_code == 403

    # Finalize expired attempt
    response = client.get(
        path + "/submission",
        headers=headers,
    )

    assert response.status_code == 200

    data = response.json()

    assert data["status"] == "submitted"
    assert data["submitted_at"] is not None
    assert data["answers"][0]["answer_text"] == "A"

    # Prevent restarting an expired examination
    assert client.post(
        path + "/start", json=CHECKS,
        headers=headers,
    ).status_code == 403




def test_grading_api(client, db_session, exam_context, monkeypatch):
    from backend.app import assessment_grading

    ctx = exam_context
    path = ctx["path"]
    headers = ctx["headers"]
    recruiter = ctx["recruiter"]

    calls = []

    def fake_evaluate(question, answer_text, **kwargs):
        calls.append(question.id)
        return assessment_grading.ShortAnswerGrade(
            awarded_marks=2,
            feedback="Correct explanation.",
        )

    monkeypatch.setattr(
        assessment_grading,
        "evaluate_short_answer",
        fake_evaluate,
    )

    assert client.post(
        path + "/grade"
    ).status_code == 401

    assert client.post(
        path + "/grade", headers=headers
    ).status_code == 403

    assert client.post(
        path + "/grade", headers=recruiter
    ).status_code == 404

    assert client.post(
        path + "/start", json=CHECKS, headers=headers
    ).status_code == 200

    assert client.post(
        path + "/grade", headers=recruiter
    ).status_code == 409

    assert client.put(
        path + "/answers",
        headers=headers,
        json={"answers": [
            {
                "question_id": ctx["question_id"],
                "answer_text": "A",
            },
            {
                "question_id": ctx["short_id"],
                "answer_text": "Correct explanation",
            },
        ]},
    ).status_code == 200

    assert client.post(
        path + "/submit", headers=headers
    ).status_code == 200

    response = client.post(
        path + "/grade", headers=recruiter
    )

    assert response.status_code == 200, response.text
    result = response.json()

    assert result["status"] == "graded"
    assert result["total_score"] == 3
    assert result["total_marks"] == 20

    db_session.expire_all()

    submission = db_session.get(
        AssessmentSubmission,
        result["submission_id"],
    )

    assert submission.status == "graded"
    assert submission.total_score == 3
    assert len(submission.answers) == 15

    answers = {
        a.question_id: a for a in submission.answers
    }

    assert answers[ctx["question_id"]].awarded_marks == 1
    assert answers[ctx["short_id"]].awarded_marks == 2

    db_session.expire_all()
    results = client.get(path + "/results", headers=recruiter).json()
    assert results["status"] == "graded"
    assert (results["total_score"], results["mcq_score"], results["short_answer_score"]) == (3, 1, 2)
    assert len(results["questions"]) == 15
    short = results["questions"][10]
    assert short["candidate_answer"] == "Correct explanation"
    assert short["expected_answer"] == "Expected answer"
    assert short["awarded_marks"] == 2
    assert short["feedback"] == "Correct explanation."
    candidate = client.get(path + "/submission", headers=headers).json()
    assert all(set(answer) == {"question_id", "answer_text"} for answer in candidate["answers"])

    repeated = client.post(
        path + "/grade", headers=recruiter
    )

    assert repeated.status_code == 200
    assert repeated.json() == result
    assert len(calls) == 1


def test_grading_failure_recovery(
    client, db_session, exam_context, monkeypatch
):
    from backend.app import assessment_grading

    ctx = exam_context
    path = ctx["path"]
    headers = ctx["headers"]
    recruiter = ctx["recruiter"]

    assert client.post(
        path + "/start", json=CHECKS, headers=headers
    ).status_code == 200

    assert client.put(
        path + "/answers",
        headers=headers,
        json={"answers": [
            {
                "question_id": ctx["question_id"],
                "answer_text": "A",
            },
            {
                "question_id": ctx["short_id"],
                "answer_text": "Correct explanation",
            },
        ]},
    ).status_code == 200

    response = client.post(
        path + "/submit", headers=headers
    )
    assert response.status_code == 200
    submission_id = response.json()["id"]

    def failing_evaluator(*args, **kwargs):
        raise assessment_grading.AssessmentGradingError(
            "Provider unavailable"
        )

    monkeypatch.setattr(
        assessment_grading,
        "evaluate_short_answer",
        failing_evaluator,
    )

    response = client.post(
        path + "/grade", headers=recruiter
    )
    assert response.status_code == 503

    db_session.expire_all()

    submission = db_session.get(
        AssessmentSubmission, submission_id
    )

    assert submission.status == "submitted"
    assert submission.total_score is None

    answers = {
        a.question_id: a for a in submission.answers
    }

    assert answers[ctx["question_id"]].awarded_marks == 1
    assert answers[ctx["short_id"]].awarded_marks is None

    def recovered_evaluator(*args, **kwargs):
        return assessment_grading.ShortAnswerGrade(
            awarded_marks=2,
            feedback="Correct explanation.",
        )

    monkeypatch.setattr(
        assessment_grading,
        "evaluate_short_answer",
        recovered_evaluator,
    )

    response = client.post(
        path + "/grade", headers=recruiter
    )

    assert response.status_code == 200
    assert response.json()["status"] == "graded"
    assert response.json()["total_score"] == 3


def test_foreign_recruiter_cannot_grade(
    client, exam_context, monkeypatch
):
    from backend.app import assessment_grading

    ctx = exam_context
    path = ctx["path"]

    foreign = register_user(client, role="recruiter")
    token = login_user(client, foreign["email"])

    foreign_headers = {
        "Authorization": f"Bearer {token}"
    }

    assert client.post(
        path + "/start", json=CHECKS, headers=ctx["headers"]
    ).status_code == 200

    assert client.post(
        path + "/submit", headers=ctx["headers"]
    ).status_code == 200

    def forbidden_evaluation(*args, **kwargs):
        pytest.fail("Unauthorized grading was triggered.")

    monkeypatch.setattr(
        assessment_grading,
        "evaluate_short_answer",
        forbidden_evaluation,
    )

    response = client.post(
        path + "/grade", headers=foreign_headers
    )

    assert response.status_code == 404

    response = client.get(
        path + "/submission", headers=ctx["headers"]
    )

    assert response.status_code == 200
    assert response.json()["status"] == "submitted"


def test_concurrent_grading(test_engine, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from uuid import uuid4
    from sqlalchemy.orm import Session
    from backend.app.models import User, InterviewSchedule
    from backend.app import assessment_grading
    from backend.app.assessment_submission import (
        get_assessment_context,
        get_or_create_submission,
        finalize_assessment,
    )

    suffix = uuid4().hex
    user_ids = []
    application_id = None
    job_id = None
    calls = []
    barrier = Barrier(2)

    def fake_evaluate(*args, **kwargs):
        calls.append(1)
        return assessment_grading.ShortAnswerGrade(
            awarded_marks=2,
            feedback="Correct explanation.",
        )

    monkeypatch.setattr(
        assessment_grading,
        "evaluate_short_answer",
        fake_evaluate,
    )

    try:
        with Session(test_engine) as db:
            recruiter = User(
                name="Test Recruiter",
                email=f"recruiter-{suffix}@example.test",
                role="recruiter",
            )
            candidate = User(
                name="Test Candidate",
                email=f"candidate-{suffix}@example.test",
                role="candidate",
            )
            db.add_all([recruiter, candidate])
            db.flush()

            user_ids = [recruiter.id, candidate.id]
            candidate_id = candidate.id

            job = Job(
                recruiter_id=recruiter.id,
                title="AI Engineer",
                description="Python and AI",
            )
            db.add(job)
            db.flush()
            job_id = job.id

            application = Application(
                job_id=job.id,
                candidate_id=candidate.id,
                status="interview_scheduled",
            )
            db.add(application)
            db.flush()
            application_id = application.id

            schedule = create_interview_schedule(
                db,
                application_id,
                datetime.now(timezone.utc)
                + timedelta(days=1),
            )

            schedule.status = "accepted"
            schedule.scheduled_at = (
                datetime.now(timezone.utc)
                - timedelta(minutes=1)
            )
            db.flush()
            schedule_id = schedule.id

            questions = [
                {
                    "question_type": "mcq",
                    "question_text": f"Mock MCQ question {i}?",
                    "options": ["A", "B", "C", "D"],
                    "correct_answer": "A",
                    "marks": 1,
                }
                for i in range(10)
            ]

            questions.extend([
                {
                    "question_type": "short_answer",
                    "question_text": f"Short question {i}?",
                    "correct_answer": "Expected answer",
                    "grading_criteria": "Accuracy",
                    "marks": 2,
                }
                for i in range(5)
            ])

            assessment = store_written_assessment(
                db,
                schedule_id,
                GeneratedAssessment.model_validate(
                    {"questions": questions}
                ),
            )

            submission = get_or_create_submission(
                db, assessment
            )

            from backend.app.models import AssessmentAnswer

            submission.answers.append(
                AssessmentAnswer(
                    question_id=assessment.questions[10].id,
                    answer_text="Correct explanation",
                )
            )

            finalize_assessment(db, schedule, submission)
            submission_id = submission.id
            db.commit()

        def grade():
            with Session(test_engine) as db:
                barrier.wait(timeout=10)

                schedule, assessment = get_assessment_context(
                    db,
                    application_id,
                    schedule_id,
                    candidate_id,
                )

                submission = db.query(
                    AssessmentSubmission
                ).filter(
                    AssessmentSubmission.id == submission_id
                ).populate_existing().one()

                assessment_grading.grade_complete_assessment(
                    submission
                )

                result = (
                    submission.status,
                    submission.total_score,
                )
                db.commit()
                return result

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(grade)
                for _ in range(2)
            ]
            results = [
                future.result(timeout=20)
                for future in futures
            ]

        assert results == [
            ("graded", 2),
            ("graded", 2),
        ]
        assert len(calls) == 1

        with Session(test_engine) as db:
            submission = db.get(
                AssessmentSubmission, submission_id
            )
            assert submission.status == "graded"
            assert submission.total_score == 2
            assert len(submission.answers) == 15

    finally:
        with Session(test_engine) as db:
            if application_id is not None:
                db.query(InterviewSchedule).filter(
                    InterviewSchedule.application_id
                    == application_id
                ).delete(synchronize_session=False)

                db.query(Application).filter(
                    Application.id == application_id
                ).delete(synchronize_session=False)

            if job_id is not None:
                db.query(Job).filter(
                    Job.id == job_id
                ).delete()

            db.query(User).filter(
                User.id.in_(user_ids)
            ).delete(synchronize_session=False)

            db.commit()


def test_recruiter_results_visibility_and_expiry(client, db_session, exam_context):
    ctx = exam_context
    path = ctx["path"]
    url = path + "/results"
    owner = ctx["recruiter"]
    assert client.get(url).status_code == 401
    assert client.get(url, headers=owner).json()["status"] == "not_started"
    assert client.get(path.rsplit("/", 2)[0] + "/0/assessment/results", headers=owner).status_code == 404
    assert client.post(path + "/start", json=CHECKS, headers=ctx["headers"]).status_code == 200
    assert client.put(path + "/answers", headers=ctx["headers"], json={
        "answers": [{"question_id": ctx["short_id"], "answer_text": "Private draft"}]
    }).status_code == 200
    draft = client.get(url, headers=owner).json()
    assert draft["status"] == "in_progress"
    assert draft["questions"] == []
    assert draft["total_score"] is None

    schedule = ctx["schedule"]
    schedule.scheduled_at = datetime.now(timezone.utc) - timedelta(minutes=schedule.duration_minutes + 1)
    db_session.commit()
    submitted = client.get(url, headers=owner).json()
    assert submitted["status"] == "submitted"
    assert submitted["mcq_score"] == 0
    assert submitted["short_answer_score"] is None
    assert submitted["questions"][10]["candidate_answer"] == "Private draft"
    assert submitted["questions"][10]["awarded_marks"] is None
    db_session.expire_all()
    assert db_session.query(AssessmentSubmission).filter_by(
        assessment_id=ctx["assessment_id"]
    ).one().status == "submitted"
    assert client.get(url, headers=ctx["headers"]).status_code == 403
    foreign = register_user(client, role="recruiter")
    token = login_user(client, foreign["email"])
    assert client.get(url, headers={"Authorization": f"Bearer {token}"}).status_code == 404


def test_proctoring_security_and_review(client, db_session, exam_context):
    from uuid import uuid4

    ctx = exam_context
    path, candidate = ctx["path"], ctx["headers"]
    url = path + "/proctoring-events"
    batch = {"events": [
        {"event_id": str(uuid4()), "event_type": kind}
        for kind in ("monitoring_started", "page_hidden", "page_visible", "camera_unavailable",
                     "camera_restored", "microphone_unavailable")
    ]}

    def report(headers=candidate, payload=batch):
        return client.post(url, headers=headers, json=payload).status_code

    assert report({}) == 401
    assert report(ctx["recruiter"]) == 403
    assert report(ctx["outsider"]) == 404
    assert report() == 409
    assert client.post(path + "/start", headers=candidate).status_code == 422
    for field in CHECKS:
        assert client.post(path + "/start", headers=candidate,
                           json={**CHECKS, field: False}).status_code == 409
    assert client.get(path + "/submission", headers=candidate).status_code == 404
    assert client.post(path + "/start", headers=candidate, json=CHECKS).status_code == 200
    item = batch["events"][0]
    for invalid in ([], [item, item], [{**item, "event_type": "unknown"}],
                    [{**item, "event_id": "bad"}], [{**item, "audio": "forbidden"}],
                    [{"event_id": str(uuid4()), "event_type": "page_hidden"} for _ in range(13)]):
        assert report(payload={"events": invalid}) == 422
    assert report() == report() == 204
    assert report(payload={"events": [{**item, "event_type": "page_hidden"}]}) == 409
    db_session.expire_all()
    summary = client.get(path + "/results", headers=ctx["recruiter"]).json()["proctoring"]
    assert summary["indicator_count"] == 3
    assert summary["counts"] == {"camera_unavailable": 1, "page_hidden": 1, "microphone_unavailable": 1}
    assert len(summary["events"]) == 6
    assert all(datetime.fromisoformat(e["received_at"]).tzinfo for e in summary["events"])
    assert "proctoring" not in client.get(path + "/submission", headers=candidate).json()
    assert client.post(path + "/submit", headers=candidate).status_code == 200
    assert report() == 409
    assert client.get(path + "/results", headers=ctx["recruiter"]).json()["proctoring"] == summary


def test_proctoring_limit_and_deadline(client, db_session, exam_context):
    from uuid import uuid4

    ctx = exam_context
    path, headers = ctx["path"], ctx["headers"]
    assert client.post(path + "/start", headers=headers, json=CHECKS).status_code == 200

    def send():
        return client.post(path + "/proctoring-events", headers=headers, json={
            "events": [{"event_id": str(uuid4()), "event_type": "page_hidden"} for _ in range(10)]
        }).status_code

    assert [send() for _ in range(4)] == [204, 204, 204, 429]
    schedule = ctx["schedule"]
    schedule.scheduled_at = datetime.now(timezone.utc) - timedelta(minutes=schedule.duration_minutes)
    db_session.commit()
    assert send() == 403
    results = client.get(path + "/results", headers=ctx["recruiter"]).json()
    assert results["status"] == "submitted"
    assert results["proctoring"]["indicator_count"] == 30


def test_proctoring_migration_round_trip(db_session):
    from importlib import import_module
    from uuid import uuid4

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import inspect, text

    migration = import_module("backend.migrations.versions.f328ba109cd2_proctoring_events")
    # The fixture rolls back this schema along with the test transaction.
    connection = db_session.connection()
    schema = "proctoring_test_" + uuid4().hex
    connection.execute(text(f"CREATE SCHEMA {schema}"))
    connection.execute(text(f"SET LOCAL search_path TO {schema}"))
    connection.execute(text("CREATE TABLE assessment_submissions (id INTEGER PRIMARY KEY)"))
    with Operations.context(MigrationContext.configure(connection)):
        migration.upgrade()
        inspector = inspect(connection)
        assert inspector.has_table("proctoring_events", schema=schema)
        assert inspector.get_foreign_keys("proctoring_events", schema=schema)[0]["options"]["ondelete"] == "CASCADE"
        assert inspector.get_unique_constraints("proctoring_events", schema=schema)[0]["column_names"] == [
            "submission_id", "event_id"
        ]
        migration.downgrade()
        assert not inspect(connection).has_table("proctoring_events", schema=schema)
