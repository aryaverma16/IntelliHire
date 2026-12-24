from datetime import datetime, timezone

from .schemas import CandidateScoreResponse, CandidateReportResponse


def generate_candidate_report(
    score: CandidateScoreResponse,
    candidate_name: str,
    job_title: str,
) -> CandidateReportResponse:

    if score.overall_score is None:
        summary = "Insufficient evidence to calculate an overall match score."
    else:
        summary = (
            f"The candidate has a match score of "
            f"{score.overall_score:.1f}/100 for the {job_title} position."
        )

    summary += (
        f" The analysis identifies {len(score.strengths)} strengths "
        f"and {len(score.skill_gaps)} potential skill gaps."
    )
    strength_labels = [
        item["label"]
        for item in score.strengths
        if item.get("label")
    ]

    if strength_labels:
        summary += (
            " Identified strengths include "
            + ", ".join(strength_labels[:5])
            + "."
        )

    if score.skill_gaps:
        summary += (
            " Potential skill gaps require recruiter "
            "verification and do not establish a lack of ability."
        )

    summary += " This report supports human review, not automatic hiring decisions."
    if score.analysis_status != "completed":
        summary += " The analysis is incomplete or partial."

    if score.is_stale:
        summary += " The analysis is outdated and requires refreshing."

    return CandidateReportResponse(
        **score.model_dump(),
        candidate_name=candidate_name,
        job_title=job_title,
        summary=summary,
        generated_at=datetime.now(timezone.utc),
    )