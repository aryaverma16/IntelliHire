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