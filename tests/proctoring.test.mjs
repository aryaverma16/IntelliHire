// Run with node --test tests/proctoring.test.mjs. No browser or hardware access.
import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
const source = readFileSync(new URL("../streamlit_app/proctoring.js", import.meta.url));
const {default: monitor} = await import("data:text/javascript;base64," + source.toString("base64"));

function setup(getUserMedia) {
    globalThis.document = Object.assign(new EventTarget(), {hidden: false});
    globalThis.window = new EventTarget();
    Object.defineProperty(globalThis, "navigator", {value: {mediaDevices: {getUserMedia}}, configurable: true});
    const elements = {button: {}, output: {}, p: {}};
    const root = {querySelector: key => elements[key]};
    const reports = [];
    function render(active, deadline = Date.now() + 60000) {
        return monitor({parentElement: root, data: {active, deadline},
            setStateValue: (_, report) => reports.push(report)});
    }
    const cleanup = render(false);
    return {...elements, reports, render, cleanup};
}

function devices() {
    const tracks = ["video", "audio"].map(kind => Object.assign(new EventTarget(), {
        kind, enabled: true, muted: false, readyState: "live",
        stop() { this.readyState = "ended"; },
    }));
    return {getTracks: () => tracks};
}

test("consent, denial, retry, stable rerenders, transitions and unmount", async t => {
    let calls = 0;
    const first = devices(), second = devices();
    const ui = setup(async options => {
        assert.deepEqual(options, {video: true, audio: true});
        if (++calls === 1) throw Error();
        return calls === 2 ? first : second;
    });
    t.after(ui.cleanup);
    assert.equal(calls, 0);
    await ui.button.onclick();
    assert.match(ui.p.textContent, /denied/);
    assert.equal(ui.reports.at(-1).checked, false);
    await ui.button.onclick();
    assert.equal(ui.reports.at(-1).checked, true);
    ui.render(true);
    ui.render(true);
    assert.equal(calls, 2);
    for (const hidden of [true, true, false]) {
        document.hidden = hidden;
        document.dispatchEvent(new Event("visibilitychange"));
    }
    const [camera, mic] = first.getTracks();
    mic.muted = true;
    mic.dispatchEvent(new Event("mute"));
    mic.muted = false;
    mic.dispatchEvent(new Event("unmute"));
    camera.stop();
    camera.dispatchEvent(new Event("ended"));
    assert.equal(ui.button.hidden, false);
    await ui.button.onclick();
    assert.equal(mic.readyState, "ended");
    assert.deepEqual(ui.reports.at(-1).events.map(e => e.event_type), [
        "monitoring_started", "page_hidden", "page_visible", "microphone_unavailable",
        "microphone_restored", "camera_unavailable", "camera_restored",
    ]);
    ui.cleanup();
    assert.ok(second.getTracks().every(t => t.readyState === "ended"));
});

test("expiry and navigation release tracks, including late grants", async () => {
    const stream = devices();
    const ui = setup(async () => stream);
    await ui.button.onclick();
    ui.render(true, Date.now() - 1);
    assert.ok(stream.getTracks().every(t => t.readyState === "ended"));
    const late = devices();
    const other = setup(async () => late);
    const granting = other.button.onclick();
    window.dispatchEvent(new Event("pagehide"));
    await granting;
    assert.ok(late.getTracks().every(t => t.readyState === "ended"));
});
