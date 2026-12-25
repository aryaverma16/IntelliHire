from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from .models import InterviewSchedule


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

    schedule = InterviewSchedule(
        application_id=application_id,
        scheduled_at=scheduled_at,
        duration_minutes=30,
        status="pending",
    )

    db.add(schedule)
    db.flush()

    return schedule