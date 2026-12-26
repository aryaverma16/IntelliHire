from datetime import datetime
import uuid

from backend.app.models import Application, Job, User

from conftest import login_user, register_user


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_authentication_required_and_roles_enforced(client):
    no_auth = client.get("/jobs")
    assert no_auth.status_code == 401

    candidate = register_user(client)
    candidate_token = login_user(client, candidate["email"])
    forbidden_job = client.post(
        "/jobs",
        headers=_auth(candidate_token),
        json={"title": "No", "description": "Candidate cannot create", "location": None},
    )
    assert forbidden_job.status_code == 403

    recruiter = register_user(client, role="recruiter")
    recruiter_token = login_user(client, recruiter["email"])
    recruiter_application = client.post(
        "/applications",
        headers=_auth(recruiter_token),
        json={"job_id": 1},
    )
    assert recruiter_application.status_code == 403


def test_recruiter_and_candidate_records_are_scoped(client, db_session):
    recruiter_a = register_user(client, role="recruiter")
    recruiter_b = register_user(client, role="recruiter")
    candidate_a = register_user(client)
    candidate_b = register_user(client)

    job_a = Job(recruiter_id=recruiter_a["id"], title="A", description="Job A")
    job_b = Job(recruiter_id=recruiter_b["id"], title="B", description="Job B")
    db_session.add_all([job_a, job_b])
    db_session.flush()
    application_a = Application(job_id=job_a.id, candidate_id=candidate_a["id"])
    application_b = Application(job_id=job_b.id, candidate_id=candidate_b["id"])
    db_session.add_all([application_a, application_b])
    db_session.commit()

    token_recruiter_a = login_user(client, recruiter_a["email"])
    token_recruiter_b = login_user(client, recruiter_b["email"])
    token_candidate_a = login_user(client, candidate_a["email"])
    token_candidate_b = login_user(client, candidate_b["email"])

    jobs_a = client.get("/jobs", headers=_auth(token_recruiter_a))
    assert [job["id"] for job in jobs_a.json()] == [job_a.id]
    assert client.get(f"/jobs/{job_a.id}", headers=_auth(token_recruiter_b)).status_code == 404

    apps_a = client.get("/applications", headers=_auth(token_candidate_a))
    assert [item["id"] for item in apps_a.json()] == [application_a.id]
    assert client.get(
        f"/applications/{application_a.id}", headers=_auth(token_candidate_b)
    ).status_code == 404
    assert client.get(
        f"/applications/{application_a.id}", headers=_auth(token_recruiter_b)
    ).status_code == 404
    assert client.get(
        f"/applications/{application_a.id}", headers=_auth(token_recruiter_a)
    ).status_code == 200


def test_client_supplied_identity_cannot_be_spoofed(client):
    candidate_a = register_user(client)
    candidate_b = register_user(client)
    candidate_token = login_user(client, candidate_a["email"])
    recruiter = register_user(client, role="recruiter")
    job = client.post(
        "/jobs",
        headers=_auth(login_user(client, recruiter["email"])),
        json={"title": "Role", "description": "Description"},
    ).json()
    response = client.post(
        "/applications",
        headers=_auth(candidate_token),
        json={"job_id": job["id"], "candidate_id": candidate_b["id"]},
    )
    assert response.status_code == 403


def test_recruiter_can_set_interview_scheduled_and_cannot_change_foreign_application(client, db_session):
    recruiter_a = register_user(client, role="recruiter")
    recruiter_b = register_user(client, role="recruiter")
    candidate = register_user(client)
    job = Job(recruiter_id=recruiter_a["id"], title="Engineer", description="Python role")
    db_session.add(job)
    db_session.flush()
    application = Application(job_id=job.id, candidate_id=candidate["id"])
    db_session.add(application)
    db_session.commit()

    owner_token = login_user(client, recruiter_a["email"])
    other_token = login_user(client, recruiter_b["email"])
    path = f"/applications/{application.id}/status"

    blocked = client.patch(
        path,
        headers=_auth(owner_token),
        json={"status": "interview_scheduled"},
    )
    assert blocked.status_code == 409

    updated = client.patch(
        path,
        headers=_auth(owner_token),
        json={"status": "shortlisted"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["status"] == "interview_scheduled"

    assert client.patch(
        path,
        headers=_auth(other_token),
        json={"status": "rejected"},
    ).status_code == 404

    assert client.patch(
        path,
        headers=_auth(owner_token),
        json={"status": "interview"},
    ).status_code == 422
    from backend.app.models import InterviewSchedule

    db_session.expire_all()

    schedules = db_session.query(InterviewSchedule).filter(
        InterviewSchedule.application_id == application.id
    ).all()

    assert len(schedules) == 1
    assert schedules[0].status == "pending"
    assert schedules[0].duration_minutes == 30
    repeated = client.patch(
        path,
        headers=_auth(owner_token),
        json={"status": "shortlisted"},
    )

    assert repeated.status_code == 200, repeated.text
    assert repeated.json()["status"] == "interview_scheduled"

    db_session.expire_all()

    assert db_session.query(InterviewSchedule).filter(
        InterviewSchedule.application_id == application.id
    ).count() == 1


def test_approval_rolls_back_on_scheduling_failure(
    client, db_session, monkeypatch
):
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
    )
    db_session.add(application)
    db_session.commit()

    original_status = application.status

    original_scheduler = main.automatically_schedule_interview

    def fail_scheduling(db, application_id):
        original_scheduler(db, application_id)
        raise ValueError("Simulated failure after interview creation.")

    monkeypatch.setattr(
        main,
        "automatically_schedule_interview",
        fail_scheduling,
    )

    token = login_user(client, recruiter["email"])

    response = client.patch(
        f"/applications/{application.id}/status",
        headers=_auth(token),
        json={"status": "shortlisted"},
    )

    assert response.status_code == 409

    db_session.expire_all()

    assert application.status == original_status

    assert db_session.query(InterviewSchedule).filter(
        InterviewSchedule.application_id == application.id
    ).count() == 0


def test_interview_schedule_access_and_acceptance(client, db_session):
    recruiter = register_user(client, role="recruiter")
    candidate = register_user(client)
    other_candidate = register_user(client)
    other_recruiter = register_user(client, role="recruiter")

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
    db_session.commit()

    recruiter_token = login_user(client, recruiter["email"])
    candidate_token = login_user(client, candidate["email"])
    other_token = login_user(client, other_candidate["email"])
    other_recruiter_token = login_user(client, other_recruiter["email"])

    base = f"/applications/{application.id}"
    path = f"{base}/interview-schedule"

    assert client.get(
        path, headers=_auth(candidate_token)
    ).status_code == 404

    approval = client.patch(
        f"{base}/status",
        headers=_auth(recruiter_token),
        json={"status": "shortlisted"},
    )
    assert approval.status_code == 200

    response = client.get(
        path, headers=_auth(candidate_token)
    )
    assert response.status_code == 200

    schedule = response.json()
    assert schedule["status"] == "pending"

    assert client.get(
        path, headers=_auth(recruiter_token)
    ).status_code == 200

    assert client.get(
        path, headers=_auth(other_token)
    ).status_code == 404

    assert client.get(
        path, headers=_auth(other_recruiter_token)
    ).status_code == 404

    response_path = f"{path}/{schedule['id']}"

    assert client.patch(
        response_path,
        headers=_auth(other_token),
        json={"status": "accepted"},
    ).status_code == 404

    assert client.patch(
        response_path,
        headers=_auth(recruiter_token),
        json={"status": "accepted"},
    ).status_code == 403

    accepted = client.patch(
        response_path,
        headers=_auth(candidate_token),
        json={"status": "accepted"},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    assert accepted.json()["responded_at"] is not None

    repeated = client.patch(
        response_path,
        headers=_auth(candidate_token),
        json={"status": "accepted"},
    )
    assert repeated.status_code == 409


def test_candidate_declines_interview(client, db_session):
    from backend.app.interview_scheduling import (
        get_active_interview,
        has_interview_conflict,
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
    db_session.commit()

    recruiter_token = login_user(client, recruiter["email"])
    candidate_token = login_user(client, candidate["email"])

    base = f"/applications/{application.id}"

    approval = client.patch(
        f"{base}/status",
        headers=_auth(recruiter_token),
        json={"status": "shortlisted"},
    )
    assert approval.status_code == 200

    path = f"{base}/interview-schedule"

    schedule = client.get(
        path, headers=_auth(candidate_token)
    ).json()

    declined = client.patch(
        f"{path}/{schedule['id']}",
        headers=_auth(candidate_token),
        json={"status": "declined"},
    )

    assert declined.status_code == 200, declined.text
    assert declined.json()["status"] == "declined"
    assert declined.json()["responded_at"] is not None

    db_session.expire_all()

    assert application.status == "reviewing"
    assert get_active_interview(db_session, application.id) is None

    assert not has_interview_conflict(
        db_session,
        recruiter["id"],
        candidate["id"],
        datetime.fromisoformat(schedule["scheduled_at"]),
    )