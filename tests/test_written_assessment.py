from datetime import datetime, timedelta, timezone

import pytest

from backend.app.models import (
    Application,
    Job,
    WrittenAssessment,
    AssessmentQuestion,
)
from backend.app.schemas import GeneratedAssessment
from backend.app.interview_scheduling import (
    create_interview_schedule,
)
from backend.app.written_assessment import (
    store_written_assessment,
)

from conftest import register_user


def test_store_written_assessment(client, db_session):
    recruiter = register_user(client, role="recruiter")
    candidate = register_user(client)

    job = Job(
        recruiter_id=recruiter["id"],
        title="Frontend Developer",
        description="React, JavaScript and CSS",
    )
    db_session.add(job)
    db_session.flush()

    application = Application(
        job_id=job.id,
        candidate_id=candidate["id"],
    )
    db_session.add(application)
    db_session.flush()

    schedule = create_interview_schedule(
        db_session,
        application.id,
        datetime.now(timezone.utc) + timedelta(days=1),
    )

    questions = []

    for i in range(10):
        questions.append({
            "question_type": "mcq",
            "question_text": f"Mock MCQ {i + 1}?",
            "options": ["A", "B", "C", "D"],
            "correct_answer": "A",
            "grading_criteria": None,
            "marks": 1,
        })

    for i in range(5):
        questions.append({
            "question_type": "short_answer",
            "question_text": f"Mock short answer {i + 1}?",
            "options": None,
            "correct_answer": "Expected answer",
            "grading_criteria": "Award marks for accuracy.",
            "marks": 2,
        })

    generated = GeneratedAssessment.model_validate({
        "questions": questions,
    })

    # Reject storage before candidate acceptance
    with pytest.raises(ValueError, match="accepted"):
        store_written_assessment(
            db_session, schedule.id, generated
        )

    schedule.status = "accepted"
    db_session.flush()

    # Store assessment
    assessment = store_written_assessment(
        db_session, schedule.id, generated
    )

    assert assessment.id is not None
    assert assessment.schedule_id == schedule.id
    assert assessment.status == "generated"
    assert assessment.total_marks == 20
    assert len(assessment.questions) == 15

    # Verify database records
    stored_questions = (
        db_session.query(AssessmentQuestion)
        .filter(
            AssessmentQuestion.assessment_id == assessment.id
        )
        .order_by(AssessmentQuestion.position)
        .all()
    )

    assert len(stored_questions) == 15
    assert stored_questions[0].correct_answer == "A"
    assert stored_questions[-1].marks == 2

    assert [q.position for q in stored_questions] == list(
        range(1, 16)
    )

    # Verify duplicate prevention
    repeated = store_written_assessment(
        db_session, schedule.id, generated
    )

    assert repeated.id == assessment.id

    assert (
        db_session.query(WrittenAssessment)
        .filter(WrittenAssessment.schedule_id == schedule.id)
        .count()
    ) == 1

    assert (
        db_session.query(AssessmentQuestion)
        .filter(
            AssessmentQuestion.assessment_id == assessment.id
        )
        .count()
    ) == 15


@pytest.mark.parametrize(
    "response_status, provider_fails, expected_count",
    [
        ("accepted", False, 1),
        ("declined", False, 0),
        ("accepted", True, 0),
    ],
)
def test_automatic_assessment_generation(
    client,
    db_session,
    monkeypatch,
    response_status,
    provider_fails,
    expected_count,
):
    from conftest import login_user
    from backend.app import main
    from backend.app.models import InterviewSchedule

    recruiter = register_user(client, role="recruiter")
    candidate = register_user(client)

    job = Job(
        recruiter_id=recruiter["id"],
        title="AI Engineer",
        description="Python and AI",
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

    application_id = application.id
    schedule_id = schedule.id

    db_session.commit()

    questions = [
        {
            "question_type": "mcq",
            "question_text": f"Mock MCQ {i + 1}?",
            "options": ["A", "B", "C", "D"],
            "correct_answer": "A",
            "grading_criteria": None,
            "marks": 1,
        }
        for i in range(10)
    ]

    questions.extend([
        {
            "question_type": "short_answer",
            "question_text": f"Mock short answer {i + 1}?",
            "options": None,
            "correct_answer": "Expected answer",
            "grading_criteria": "Award marks for accuracy.",
            "marks": 2,
        }
        for i in range(5)
    ])

    generated = GeneratedAssessment.model_validate(
        {"questions": questions}
    )

    calls = []

    monkeypatch.setattr(
        main,
        "_build_written_assessment_evidence",
        lambda db, application: [
            {
                "source_type": "job_description",
                "excerpt": "Python and AI",
            },
            {
                "source_type": "resume",
                "excerpt": "Python project experience",
            },
        ],
    )

    def mock_generate(evidence):
        calls.append(evidence)

        if provider_fails:
            raise main.AssessmentGenerationError(
                "Simulated provider failure."
            )

        return generated

    monkeypatch.setattr(
        main,
        "generate_written_assessment",
        mock_generate,
    )

    token = login_user(client, candidate["email"])

    response = client.patch(
        f"/applications/{application_id}/interview-schedule/{schedule_id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"status": response_status},
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == response_status

    db_session.expire_all()

    saved_schedule = db_session.get(
        InterviewSchedule, schedule_id
    )
    assert saved_schedule.status == response_status

    assessments = (
        db_session.query(WrittenAssessment)
        .filter(WrittenAssessment.schedule_id == schedule_id)
        .all()
    )

    assert len(assessments) == expected_count
    assert len(calls) == int(response_status == "accepted")

    if expected_count:
        assert len(assessments[0].questions) == 15
        assert assessments[0].total_marks == 20

    retry_path = (
        f"/applications/{application_id}"
        f"/interview-schedule/{schedule_id}/assessment/retry"
    )

    headers = {"Authorization": f"Bearer {token}"}

    other_candidate = register_user(client)
    other_token = login_user(client, other_candidate["email"])

    unauthorized = client.post(
        retry_path,
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert unauthorized.status_code == 404

    if response_status == "declined":
        retry = client.post(retry_path, headers=headers)
        assert retry.status_code == 409
        assert len(calls) == 0
        return

    if provider_fails:
        failed_retry = client.post(retry_path, headers=headers)
        assert failed_retry.status_code == 503

        provider_fails = False

    retry = client.post(retry_path, headers=headers)
    assert retry.status_code == 200, retry.text
    assert retry.json() == {"status": "generated"}

    call_count = len(calls)

    repeated = client.post(retry_path, headers=headers)
    assert repeated.status_code == 200
    assert len(calls) == call_count

    db_session.expire_all()

    assert (
        db_session.query(WrittenAssessment)
        .filter(WrittenAssessment.schedule_id == schedule_id)
        .count()
    ) == 1


def test_secure_assessment_access(client, db_session):
    from conftest import login_user

    recruiter = register_user(client, role="recruiter")
    candidate = register_user(client)
    other_candidate = register_user(client)

    job = Job(
        recruiter_id=recruiter["id"],
        title="AI Engineer",
        description="Python and AI",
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

    application_id = application.id
    schedule_id = schedule.id
    db_session.commit()

    token = login_user(client, candidate["email"])
    other_token = login_user(client, other_candidate["email"])
    recruiter_token = login_user(client, recruiter["email"])

    path = (
        f"/applications/{application_id}"
        f"/interview-schedule/{schedule_id}/assessment"
    )

    headers = {"Authorization": f"Bearer {token}"}

    # Unauthenticated access
    assert client.get(path).status_code == 401

    # Another candidate cannot access the assessment
    assert client.get(
        path,
        headers={"Authorization": f"Bearer {other_token}"},
    ).status_code == 404

    # Recruiter cannot access the candidate endpoint
    assert client.get(
        path,
        headers={"Authorization": f"Bearer {recruiter_token}"},
    ).status_code == 403

    # Pending invitation
    assert client.get(path, headers=headers).status_code == 409

    schedule.status = "accepted"
    db_session.commit()

    # Assessment has not started
    assert client.get(path, headers=headers).status_code == 403
        # Move the assessment into its active time window
    schedule.scheduled_at = (
        datetime.now(timezone.utc) - timedelta(minutes=1)
    )
    db_session.commit()

    # Assessment has not been generated
    assert client.get(path, headers=headers).status_code == 404

    questions = [
        {
            "question_type": "mcq",
            "question_text": f"Mock MCQ {i + 1}?",
            "options": ["A", "B", "C", "D"],
            "correct_answer": "A",
            "grading_criteria": None,
            "marks": 1,
        }
        for i in range(10)
    ]

    questions.extend([
        {
            "question_type": "short_answer",
            "question_text": f"Mock short answer {i + 1}?",
            "options": None,
            "correct_answer": "Expected answer",
            "grading_criteria": "Award marks for accuracy.",
            "marks": 2,
        }
        for i in range(5)
    ])

    generated = GeneratedAssessment.model_validate(
        {"questions": questions}
    )

    store_written_assessment(
        db_session, schedule_id, generated
    )
    db_session.commit()

    assert client.get(path, headers=headers).status_code == 409
    assert client.post(path + "/start", headers=headers, json={
        "consent": True, "camera": True, "microphone": True,
    }).status_code == 200
    # Authorized access during the assessment
    response = client.get(path, headers=headers)
    assert response.status_code == 200, response.text

    data = response.json()

    assert data["total_marks"] == 20
    assert len(data["questions"]) == 15

    # Protect answer keys and grading criteria
    for question in data["questions"]:
        assert "correct_answer" not in question
        assert "grading_criteria" not in question

    # Assessment time has ended
    schedule.scheduled_at = (
        datetime.now(timezone.utc)
        - timedelta(minutes=schedule.duration_minutes + 1)
    )
    db_session.commit()

    assert client.get(path, headers=headers).status_code == 403
