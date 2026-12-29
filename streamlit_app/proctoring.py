"""Only boolean readiness and browser event metadata cross the component boundary."""
from pathlib import Path

import streamlit as st

from streamlit_app import api_client


MONITOR_JS = Path(__file__).with_suffix(".js").read_text()


def device_monitor(**kwargs):
    # Register against the current Streamlit runtime, including after restarts.
    monitor = st.components.v2.component(
        "assessment_monitor",
        html="""
        <output aria-live="polite">Camera and microphone not checked.</output>
        <p role="alert"></p>
        <button type="button">I consent — enable camera and microphone</button>
        """,
        css="""
        button { padding: .55rem .9rem; border-radius: .5rem; cursor: pointer;
                 background: #175e54; color: white; border: 0; font: inherit; }
        p:empty { display: none; }
        output { display: block; margin-bottom: .5rem; }
        """,
        js=MONITOR_JS,
    )
    return monitor(**kwargs)


def check_devices(schedule_id, deadline, active, path, token):
    st.markdown("**Assessment monitoring**")
    st.caption(
        "With your consent, this page checks camera and microphone availability and logs "
        "device and page visibility changes for recruiter review. No audio or video is "
        "recorded or uploaded. Monitoring ends on submission, expiry or leaving the page. "
        "The scheduled deadline continues during device checks."
    )
    result = device_monitor(
        key=f"monitor_{schedule_id}",
        data={"active": active, "deadline": int(deadline.timestamp() * 1000)},
        default={"report": {}},
        on_report_change=lambda: None,
    )
    report = result.report or {}
    if active and report.get("events"):
        key = f"reported_events_{schedule_id}"
        sent = st.session_state.setdefault(key, set())
        batch = [e for e in report["events"] if e["event_id"] not in sent]
        if batch:
            response = api_client.api_request(
                "POST", f"{path}/proctoring-events", token=token, json={"events": batch}, timeout=3
            )
            if response is not None and response.status_code == 204:
                sent.update(e["event_id"] for e in batch)
            else:
                st.warning("Some monitoring events could not be saved. Continue your assessment.")
    ready = all(report.get(k) is True for k in ("camera", "microphone", "checked"))
    if active and not ready:
        st.warning("Restore camera and microphone access. Your assessment timer is still running.")
    # Keep answers and submission usable after a mid-exam device failure.
    return ready or (active and report.get("checked") is True)
