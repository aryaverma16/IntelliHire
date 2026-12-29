"""Written assessment submission and answer persistence."""

from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import (
    Application,
    InterviewSchedule,
    WrittenAssessment,
    AssessmentSubmission,
    AssessmentAnswer,
)
from .schemas import AssessmentAnswersRequest
from .assessment_grading import grade_objective_answers


def get_assessment_context(
    db: Session,
    application_id: int,
    schedule_id: int,
    candidate_id: int,
    *,
    allow_ungenerated: bool = False,
):
    application = db.query(Application).filter(
        Application.id == application_id,
        Application.candidate_id == candidate_id,
    ).first()

    if application is None:
        raise HTTPException(404, "Application not found.")

    schedule = db.query(InterviewSchedule).filter(
        InterviewSchedule.id == schedule_id,
        InterviewSchedule.application_id == application_id,
    ).with_for_update().populate_existing().first()

    if schedule is None:
        raise HTTPException(404, "Assessment schedule not found.")

    if schedule.status != "accepted":
        raise HTTPException(409, "Assessment must be accepted first.")

    assessment = db.query(WrittenAssessment).filter(
        WrittenAssessment.schedule_id == schedule_id,
    ).first()

    if assessment is None and not allow_ungenerated:
        raise HTTPException(404, "Assessment has not been generated.")

    return schedule, assessment


def assessment_deadline(schedule):
    return schedule.scheduled_at + timedelta(
        minutes=schedule.duration_minutes
    )


def validate_assessment_window(schedule):
    now = datetime.now(timezone.utc)

    if now < schedule.scheduled_at:
        raise HTTPException(403, "Assessment has not started yet.")

    if now >= assessment_deadline(schedule):
        raise HTTPException(403, "Assessment window has ended.")


def get_or_create_submission(
    db: Session,
    assessment: WrittenAssessment,
):
    submission = db.query(AssessmentSubmission).filter(
        AssessmentSubmission.assessment_id == assessment.id,
    ).first()

    if submission is not None:
        return submission

    submission = AssessmentSubmission(
        assessment_id=assessment.id,
        status="in_progress",
    )

    db.add(submission)
    db.flush()

    return submission


def save_assessment_answers(
    db: Session,
    schedule: InterviewSchedule,
    assessment: WrittenAssessment,
    submission: AssessmentSubmission,
    payload: AssessmentAnswersRequest,
):
    validate_assessment_window(schedule)

    if submission.status != "in_progress":
        raise HTTPException(
            409, "Assessment has already been submitted."
        )

    questions = {
        question.id: question
        for question in assessment.questions
    }

    existing_answers = {
        answer.question_id: answer
        for answer in submission.answers
    }

    for item in payload.answers:
        question = questions.get(item.question_id)

        if question is None:
            raise HTTPException(
                422, "Question does not belong to this assessment."
            )

        answer_text = item.answer_text.strip()

        if question.question_type == "mcq" and answer_text:
            if answer_text not in (question.options or []):
                raise HTTPException(
                    422, "Invalid MCQ answer option."
                )

        existing = existing_answers.get(item.question_id)

        if existing is not None:
            existing.answer_text = answer_text

        else:
            submission.answers.append(
                AssessmentAnswer(
                    question_id=item.question_id,
                    answer_text=answer_text,
                )
            )

    db.flush()

    return submission


def finalize_assessment(
    db: Session,
    schedule: InterviewSchedule,
    submission: AssessmentSubmission,
):
    if submission.status in {"submitted", "graded"}:
        return submission

    now = datetime.now(timezone.utc)

    if now < schedule.scheduled_at:
        raise HTTPException(
            403, "Assessment has not started yet."
        )

    submission.status = "submitted"
    submission.submitted_at = min(
        now, assessment_deadline(schedule)
    )

    grade_objective_answers(submission)
    db.flush()

    return submission


def finalize_expired_assessment(
    db: Session,
    schedule: InterviewSchedule,
    submission: AssessmentSubmission,
):
    if (
        submission.status == "in_progress"
        and datetime.now(timezone.utc) >= assessment_deadline(schedule)
    ):
        return finalize_assessment(
            db, schedule, submission
        )

    return submission