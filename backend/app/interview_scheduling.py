from datetime import datetime, timedelta, timezone

from sqlalchemy import or_
from sqlalchemy.orm import Session

from .models import Application, InterviewSchedule, Job
def validate_interview_time(scheduled_at: datetime) -> datetime:
    if scheduled_at.tzinfo is None or scheduled_at.utcoffset() is None:
        raise ValueError("Interview time must include a timezone.")

    scheduled_at = scheduled_at.astimezone(timezone.utc)

    if scheduled_at <= datetime.now(timezone.utc):
        raise ValueError("Interview must be scheduled in the future.")

    return scheduled_at

def get_active_interview(
    db: Session,
    application_id: int,
) -> InterviewSchedule | None:
    return (
        db.query(InterviewSchedule)
        .filter(
            InterviewSchedule.application_id == application_id,
            InterviewSchedule.status.in_(["pending", "accepted"]),
        )
        .first()
    )

def create_interview_schedule(
    db: Session,
    application_id: int,
    scheduled_at: datetime,
) -> InterviewSchedule:
    scheduled_at = validate_interview_time(scheduled_at)

    existing = get_active_interview(db, application_id)

    if existing is not None:
        raise ValueError("An active interview already exists.")
    application = db.get(Application, application_id)

    if application is None:
        raise ValueError("Application not found.")

    job = db.get(Job, application.job_id)

    if job is None:
        raise ValueError("Job not found.")

    if has_interview_conflict(
        db,
        job.recruiter_id,
        application.candidate_id,
        scheduled_at,
        30,
    ):
        raise ValueError("The recruiter or candidate already has an overlapping interview.")
    schedule = InterviewSchedule(
        application_id=application_id,
        scheduled_at=scheduled_at,
        duration_minutes=30,
        status="pending",
    )

    db.add(schedule)
    db.flush()

    return schedule


def has_interview_conflict(
    db: Session,
    recruiter_id: int,
    candidate_id: int,
    scheduled_at: datetime,
    duration_minutes: int = 30,
) -> bool:
    proposed_end = scheduled_at + timedelta(
        minutes=duration_minutes
    )

    interviews = (
        db.query(InterviewSchedule)
        .join(
            Application,
            InterviewSchedule.application_id == Application.id,
        )
        .join(Job, Application.job_id == Job.id)
        .filter(
            InterviewSchedule.status.in_(["pending", "accepted"]),
            or_(
                Job.recruiter_id == recruiter_id,
                Application.candidate_id == candidate_id,
            ),
            InterviewSchedule.scheduled_at < proposed_end,
        )
        .all()
    )

    for interview in interviews:
        existing_end = interview.scheduled_at + timedelta(
            minutes=interview.duration_minutes
        )

        if scheduled_at < existing_end:
            return True

    return False