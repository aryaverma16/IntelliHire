// A keyed Streamlit v2 component lives in the page, not a cross-origin iframe.
export default function monitor({parentElement: root, data, setStateValue}) {
    if (!root.examMonitor) {
        root.examMonitor = createMonitor(root);
    }
    const state = root.examMonitor;
    state.update(data, setStateValue);
    return () => {
        state.dispose();
        delete root.examMonitor;
    };
}

function createMonitor(root) {
    const button = root.querySelector("button");
    const status = root.querySelector("output");
    const warning = root.querySelector("p");
    const devices = {camera: "video", microphone: "audio"};
    let stream, send, deadline, timer, active = false, checked = false;
    let disposed = false, pending = false, previous = {}, hidden = false;
    const events = [];

    function record(event_type) {
        events.push({event_id: crypto.randomUUID(), event_type});
        // Retain recent transitions across coalesced Streamlit reruns.
        if (events.length > 12) events.shift();
    }

    function publish() {
        send("report", {...previous, checked, events: events.slice()});
    }

    function release() {
        const old = stream;
        stream = null;
        old?.getTracks().forEach(track => track.stop());
    }

    function dispose() {
        disposed = true;
        clearInterval(timer);
        release();
        document.removeEventListener("visibilitychange", visibility);
        window.removeEventListener("pagehide", dispose);
        button.onclick = null;
        button.disabled = true;
        status.textContent = "Device checks stopped.";
    }

    function visibility() {
        if (disposed || !active || !checked || hidden === document.hidden) return;
        hidden = document.hidden;
        record(hidden ? "page_hidden" : "page_visible");
        warning.textContent = hidden ? "Assessment page hidden." :
            "You left the assessment page. Visibility changes are logged for review.";
        publish();
    }

    function inspect() {
        if (disposed) return;
        if (Date.now() >= deadline) return dispose();
        if (!stream) return;
        const current = {};
        let changed = false;
        for (const [name, kind] of Object.entries(devices)) {
            current[name] = stream.getTracks().some(t =>
                t.kind === kind && t.readyState === "live" && t.enabled && !t.muted);
            if (previous[name] !== current[name]) {
                changed = true;
                if (active && checked && previous[name] !== undefined) {
                    record(name + (current[name] ? "_restored" : "_unavailable"));
                }
            }
        }
        if (!changed) return;
        previous = current;
        const ready = current.camera && current.microphone;
        checked = checked || ready;
        status.textContent = Object.keys(devices).map(name =>
            name + (current[name] ? " available" : " unavailable")).join(" · ");
        button.hidden = ready;
        button.textContent = "Retry device checks";
        warning.textContent = ready ? "" : "Check device connections and site permissions, then retry.";
        publish();
    }

    button.onclick = async () => {
        if (disposed || pending) return;
        pending = true;
        button.disabled = true;
        warning.textContent = "Waiting for camera and microphone access…";
        try {
            const fresh = await navigator.mediaDevices.getUserMedia({video: true, audio: true});
            if (disposed || Date.now() >= deadline) {
                fresh.getTracks().forEach(track => track.stop());
                return;
            }
            release();
            stream = fresh;
            for (const track of stream.getTracks()) {
                for (const event of ["ended", "mute", "unmute"]) {
                    track.addEventListener(event, inspect);
                }
            }
            warning.textContent = "";
            inspect();
            if (!previous.camera || !previous.microphone) {
                warning.textContent = "Both devices must be available. Reconnect and retry.";
            }
        } catch {
            warning.textContent = "Access denied or devices unavailable. Use HTTPS or localhost, allow both devices in site settings and retry.";
        } finally {
            pending = false;
            button.disabled = disposed;
        }
    };
    window.addEventListener("pagehide", dispose);
    document.addEventListener("visibilitychange", visibility);
    timer = setInterval(inspect, 1000);
    return {
        dispose,
        update(data, setter) {
            const mounted = !send;
            send = setter;
            deadline = data.deadline;
            if (mounted) publish(); // Discard any stale readiness after remount.
            if (data.active && !active && checked) {
                active = true;
                record("monitoring_started");
                publish();
                visibility();
            }
            inspect();
        }
    };
}
