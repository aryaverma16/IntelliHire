from datetime import datetime, timedelta, timezone

from backend.app.models import Application, Job
from backend.app.interview_scheduling import (
    create_interview_schedule,
    get_active_interview,
)

from conftest import register_user


def test_create_interview_schedule(client, db_session):
    recruiter = register_user(client, role="recruiter")
    candidate = register_user(client)

    job = Job(
        recruiter_id=recruiter["id"],
        title="ML Engineer",
        description="Python and machine learning",
    )
    db_session.add(job)
    db_session.flush()

    application = Application(
        job_id=job.id,
        candidate_id=candidate["id"],
    )
    db_session.add(application)
    db_session.flush()

    scheduled_at = datetime.now(timezone.utc) + timedelta(days=1)

    schedule = create_interview_schedule(
        db_session,
        application.id,
        scheduled_at,
    )

    assert schedule.id is not None
    assert schedule.application_id == application.id
    assert schedule.status == "pending"
    assert schedule.duration_minutes == 30
    assert schedule.scheduled_at == scheduled_at

    active = get_active_interview(db_session, application.id)
    assert active is not None
    assert active.id == schedule.id
    import pytest

    with pytest.raises(ValueError):
        create_interview_schedule(
            db_session,
            application.id,
            scheduled_at + timedelta(days=1),
        )
    schedule.status = "declined"
    db_session.flush()

    assert get_active_interview(
        db_session, application.id
    ) is None

    new_schedule = create_interview_schedule(
        db_session,
        application.id,
        scheduled_at + timedelta(days=1),
    )

    assert new_schedule.id != schedule.id
    assert new_schedule.status == "pending"
    from backend.app.interview_scheduling import has_interview_conflict

    assert has_interview_conflict(
        db_session,
        recruiter["id"],
        candidate["id"],
        new_schedule.scheduled_at + timedelta(minutes=15),
        30,
    ) is True

    assert has_interview_conflict(
        db_session,
        recruiter["id"],
        candidate["id"],
        new_schedule.scheduled_at + timedelta(minutes=30),
        30,
    ) is False
    second_candidate = register_user(client)

    second_application = Application(
        job_id=job.id,
        candidate_id=second_candidate["id"],
    )

    db_session.add(second_application)
    db_session.flush()

    with pytest.raises(ValueError):
        create_interview_schedule(
            db_session,
            second_application.id,
            new_schedule.scheduled_at + timedelta(minutes=15),
        )

    assert get_active_interview(
        db_session, second_application.id
    ) is None
    second_recruiter = register_user(client, role="recruiter")

    second_job = Job(
        recruiter_id=second_recruiter["id"],
        title="Data Scientist",
        description="Python and statistics",
    )
    db_session.add(second_job)
    db_session.flush()

    third_application = Application(
        job_id=second_job.id,
        candidate_id=candidate["id"],
    )
    db_session.add(third_application)
    db_session.flush()

    with pytest.raises(ValueError):
        create_interview_schedule(
            db_session,
            third_application.id,
            new_schedule.scheduled_at + timedelta(minutes=15),
        )

    assert get_active_interview(
        db_session, third_application.id
    ) is None


def test_find_available_interview_slot(client, db_session):
    from backend.app.interview_scheduling import (
        generate_interview_slots,
        find_available_interview_slot,
    )

    recruiter = register_user(client, role="recruiter")
    candidate = register_user(client)

    now = datetime.now(timezone.utc)
    slots = list(generate_interview_slots(now))

    assert len(slots) >= 2

    selected = find_available_interview_slot(
        db_session,
        recruiter["id"],
        candidate["id"],
        now,
    )

    assert selected == slots[0]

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
    )
    db_session.add(application)
    db_session.flush()

    create_interview_schedule(
        db_session,
        application.id,
        slots[0],
    )

    selected = find_available_interview_slot(
        db_session,
        recruiter["id"],
        candidate["id"],
        now,
    )

    assert selected == slots[1]


def test_automatically_schedule_interview(client, db_session):
    import pytest
    from backend.app.interview_scheduling import (
        automatically_schedule_interview,
    )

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
    )
    db_session.add(application)
    db_session.flush()

    schedule = automatically_schedule_interview(
        db_session,
        application.id,
    )

    assert schedule.id is not None
    assert schedule.application_id == application.id
    assert schedule.status == "pending"
    assert schedule.duration_minutes == 30
    assert schedule.scheduled_at > datetime.now(timezone.utc)

    active = get_active_interview(
        db_session,
        application.id,
    )

    assert active is not None
    assert active.id == schedule.id

    with pytest.raises(
        ValueError,
        match="An active interview already exists.",
    ):
        automatically_schedule_interview(
            db_session,
            application.id,
        )
    original_time = schedule.scheduled_at
    schedule.status = "declined"
    db_session.flush()

    new_schedule = automatically_schedule_interview(
        db_session,
        application.id,
    )

    assert new_schedule.id != schedule.id
    assert new_schedule.status == "pending"
    assert new_schedule.scheduled_at > original_time

def test_concurrent_interview_booking(test_engine):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from uuid import uuid4
    from sqlalchemy.orm import Session
    from backend.app.models import User, InterviewSchedule
    from backend.app.interview_scheduling import (
        automatically_schedule_interview,
    )

    suffix = uuid4().hex
    user_ids = []
    application_ids = []
    job_id = None
    barrier = Barrier(2)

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
            )
            db.add(application)
            db.flush()
            application_ids = [application.id]
            db.commit()

        def book():
            with Session(test_engine) as db:
                barrier.wait(timeout=10)

                try:
                    automatically_schedule_interview(
                        db, application_ids[0]
                    )
                    db.commit()
                    return "created"
                except ValueError as exc:
                    db.rollback()
                    assert str(exc) == (
                        "An active interview already exists."
                    )
                    return "duplicate"

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(book) for _ in range(2)]
            results = [future.result(timeout=20) for future in futures]

        assert sorted(results) == ["created", "duplicate"]

        with Session(test_engine) as db:
            assert db.query(InterviewSchedule).filter(
                InterviewSchedule.application_id.in_(application_ids)
            ).count() == 1

    finally:
        with Session(test_engine) as db:
            db.query(InterviewSchedule).filter(
                InterviewSchedule.application_id.in_(application_ids)
            ).delete(synchronize_session=False)

            db.query(Application).filter(
                Application.id.in_(application_ids)
            ).delete(synchronize_session=False)

            if job_id is not None:
                db.query(Job).filter(Job.id == job_id).delete()

            db.query(User).filter(
                User.id.in_(user_ids)
            ).delete(synchronize_session=False)

            db.commit()


def test_expired_interview_rescheduling(client, db_session):
    from backend.app.interview_scheduling import (
        automatically_schedule_interview,
        expire_pending_interviews,
    )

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

    schedule = automatically_schedule_interview(
        db_session, application.id
    )

    schedule.scheduled_at = (
        datetime.now(timezone.utc) - timedelta(hours=1)
    )
    db_session.flush()

    expire_pending_interviews(db_session, application.id)

    assert schedule.status == "expired"
    assert application.status == "reviewing"
    assert get_active_interview(db_session, application.id) is None

    new_schedule = automatically_schedule_interview(
        db_session, application.id
    )

    assert new_schedule.id != schedule.id
    assert new_schedule.status == "pending"
    assert new_schedule.scheduled_at > datetime.now(timezone.utc)