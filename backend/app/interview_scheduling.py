from datetime import datetime, timedelta, timezone, time
from zoneinfo import ZoneInfo

from sqlalchemy import or_
from sqlalchemy.orm import Session

from .models import Application, InterviewSchedule, Job, User


INTERVIEW_TIMEZONE = ZoneInfo("Asia/Kolkata")
WORKING_DAY_START = time(10, 0)
WORKING_DAY_END = time(18, 0)
INTERVIEW_DURATION_MINUTES = 30
MINIMUM_NOTICE_HOURS = 24
SCHEDULING_WINDOW_DAYS = 14
def lock_interview_participants(
    db: Session,
    recruiter_id: int,
    candidate_id: int,
) -> None:
    participant_ids = sorted({recruiter_id, candidate_id})

    for participant_id in participant_ids:
        db.query(User).filter(
            User.id == participant_id
        ).with_for_update().one()
def validate_interview_time(scheduled_at: datetime) -> datetime:
    if scheduled_at.tzinfo is None or scheduled_at.utcoffset() is None:
        raise ValueError("Interview time must include a timezone.")

    scheduled_at = scheduled_at.astimezone(timezone.utc)

    if scheduled_at <= datetime.now(timezone.utc):
        raise ValueError("Interview must be scheduled in the future.")

    return scheduled_at
def expire_pending_interviews(
    db: Session,
    application_id: int,
) -> None:
    expired = (
        db.query(InterviewSchedule)
        .filter(
            InterviewSchedule.application_id == application_id,
            InterviewSchedule.status == "pending",
            InterviewSchedule.scheduled_at <= datetime.now(timezone.utc),
        )
        .all()
    )

    for schedule in expired:
        schedule.status = "expired"

    if expired:
        application = db.get(Application, application_id)

        if application and application.status == "interview_scheduled":
            application.status = "reviewing"

        db.flush()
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

    application = db.get(Application, application_id)

    if application is None:
        raise ValueError("Application not found.")

    job = db.get(Job, application.job_id)

    if job is None:
        raise ValueError("Job not found.")

    lock_interview_participants(
        db,
        job.recruiter_id,
        application.candidate_id,
    )
    expire_pending_interviews(db, application_id)
    existing = get_active_interview(db, application_id)

    if existing is not None:
        raise ValueError("An active interview already exists.")

    if has_interview_conflict(
        db,
        job.recruiter_id,
        application.candidate_id,
        scheduled_at,
        INTERVIEW_DURATION_MINUTES,
    ):
        raise ValueError(
            "The recruiter or candidate already has an overlapping interview."
        )

    schedule = InterviewSchedule(
        application_id=application_id,
        scheduled_at=scheduled_at,
        duration_minutes=INTERVIEW_DURATION_MINUTES,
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


def generate_interview_slots(now: datetime):
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Current time must include a timezone.")

    now = now.astimezone(INTERVIEW_TIMEZONE)

    earliest = now + timedelta(hours=MINIMUM_NOTICE_HOURS)
    deadline = now + timedelta(days=SCHEDULING_WINDOW_DAYS)

    current_day = earliest.date()
    duration = timedelta(minutes=INTERVIEW_DURATION_MINUTES)

    while current_day <= deadline.date():
        if current_day.weekday() < 5:
            slot = datetime.combine(
                current_day,
                WORKING_DAY_START,
                tzinfo=INTERVIEW_TIMEZONE,
            )

            day_end = datetime.combine(
                current_day,
                WORKING_DAY_END,
                tzinfo=INTERVIEW_TIMEZONE,
            )

            while slot + duration <= day_end:
                if slot >= earliest and slot + duration <= deadline:
                    yield slot.astimezone(timezone.utc)

                slot += duration

        current_day += timedelta(days=1)


def find_available_interview_slot(
    db: Session,
    recruiter_id: int,
    candidate_id: int,
    now: datetime,
    application_id: int | None = None,
) -> datetime | None:
    declined_slots = set()

    if application_id is not None:
        declined_slots = {
            row.scheduled_at
            for row in db.query(InterviewSchedule)
            .filter(
                InterviewSchedule.application_id == application_id,
                InterviewSchedule.status == "declined",
            )
            .all()
        }

    for slot in generate_interview_slots(now):
        if slot in declined_slots:
            continue

        if not has_interview_conflict(
            db,
            recruiter_id,
            candidate_id,
            slot,
            INTERVIEW_DURATION_MINUTES,
        ):
            return slot

    return None


def automatically_schedule_interview(
    db: Session,
    application_id: int,
) -> InterviewSchedule:
    application = db.get(Application, application_id)

    if application is None:
        raise ValueError("Application not found.")

    job = db.get(Job, application.job_id)

    if job is None:
        raise ValueError("Job not found.")

    lock_interview_participants(
        db,
        job.recruiter_id,
        application.candidate_id,
    )
    expire_pending_interviews(db, application_id)
    if get_active_interview(db, application_id) is not None:
        raise ValueError("An active interview already exists.")

    slot = find_available_interview_slot(
    db,
    job.recruiter_id,
    application.candidate_id,
    datetime.now(timezone.utc),
    application_id=application_id,
)

    if slot is None:
        raise ValueError("No available interview slots.")

    return create_interview_schedule(
        db,
        application_id,
        slot,
    )