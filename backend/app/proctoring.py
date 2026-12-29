"""Browser reports are advisory only. Call while holding the schedule row lock."""
from collections import Counter
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import ProctoringEvent
from .schemas import ProctoringBatch, ProctoringSummary


def store_events(db: Session, submission_id: int, batch: ProctoringBatch):
    now = datetime.now(timezone.utc)
    events = db.query(ProctoringEvent).filter_by(submission_id=submission_id)
    incoming = {str(item.event_id): item.event_type for item in batch.events}
    for saved in events.filter(ProctoringEvent.event_id.in_(incoming.keys())):
        if incoming.pop(saved.event_id) != saved.event_type:
            raise HTTPException(409, "Conflicting event identifier.")
    if not incoming:
        return
    recent = events.filter(ProctoringEvent.received_at > now - timedelta(minutes=1))
    if recent.count() + len(incoming) > 30 or events.count() + len(incoming) > 300:
        raise HTTPException(429, "Proctoring event limit reached.")
    db.add_all([
        ProctoringEvent(submission_id=submission_id, event_id=key,
                        event_type=kind, received_at=now)
        for key, kind in incoming.items()
    ])


def review_events(db: Session, submission_id: int):
    events = db.query(ProctoringEvent).filter_by(submission_id=submission_id).order_by(
        ProctoringEvent.received_at, ProctoringEvent.id
    ).all()
    counts = Counter(event.event_type for event in events if event.event_type in {
        "page_hidden", "camera_unavailable", "microphone_unavailable",
    })
    return ProctoringSummary(indicator_count=sum(counts.values()), counts=counts, events=events)
