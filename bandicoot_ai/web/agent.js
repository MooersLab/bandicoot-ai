"use strict";
document.addEventListener("DOMContentLoaded", () => {
  const log = document.getElementById("log");
  const input = document.getElementById("input");
  const sendButton = document.getElementById("send");
  const stopButton = document.getElementById("stop");
  const approvals = document.getElementById("approvals");
  let sessionId = null;
  let seen = 0;
  let timer = null;
  let pendingBox = null;
  const attachments = makeAttachments(input);
  let sentImages = [];
  const activity = document.getElementById("activity");
  const activityText = document.getElementById("activity-text");

  function clock(seconds) {
    return seconds < 60 ? seconds + " s"
      : Math.floor(seconds / 60) + " min " + (seconds % 60) + " s";
  }

  // The banner above the message box and the tab title both say whether the
  // agent is still working.
  function showActivity(state) {
    let kind = "idle";
    let text = "Idle. No task is running.";
    let title = "Agent";
    if (state.running) {
      kind = state.phase === "approval" ? "approval" : "working";
      text = "Working, step " + state.step + " of at most " + state.max_steps +
        ": " + state.phase_text + " (" + clock(state.elapsed) + ")";
      title = state.phase === "approval" ? "(needs approval) Agent" : "(working) Agent";
    } else if (state.outcome) {
      kind = state.outcome === "Finished" ? "done" : "failed";
      text = state.outcome + ". The agent is no longer running.";
      title = (state.outcome === "Finished" ? "(done) " : "(stopped) ") + "Agent";
    }
    activity.className = "activity " + kind;
    activityText.textContent = text;
    document.title = title + " - Bandicoot AI";
  }

  function add(kind, who, body) {
    const box = el("div", { class: "msg " + kind }, [el("span", { class: "who", text: who })]);
    box.append(body);
    log.append(box);
    scrollDown();
    return box;
  }

  function show(event) {
    if (event.type === "user") {
      const box = add("user", "You", el("div", { text: event.text }));
      if (event.images) box.append(...imageNodes(sentImages.shift() || []));
    } else if (event.type === "assistant") {
      const body = el("div");
      renderRich(body, event.text, false);
      add("assistant", "Agent", body);
    } else if (event.type === "command") {
      add("assistant", "Ran in Bandicoot", el("pre", { text: event.code }));
    } else if (event.type === "result") {
      add("assistant", "Output", el("pre", { class: "out" + (event.ok ? "" : " bad"), text: event.text }));
    } else if (event.type === "declined") {
      add("info", "Declined", el("pre", { text: event.code }));
    } else if (event.type === "error") {
      add("error", "Problem", el("div", { text: event.text + "\nCheck the Wiring page." }));
    } else if (event.type === "done") {
      add("done" + (event.ok ? "" : " failed"), "Status", el("div", { text: event.text }));
    } else if (event.type === "info") {
      add("info", "Note", el("div", { text: event.text }));
    }
  }

  async function answer(approve) {
    if (pendingBox) { pendingBox.remove(); pendingBox = null; }
    await api("agent/approve", { id: sessionId, approve: approve });
  }

  function showPending(pending) {
    if (!pending) {
      if (pendingBox) { pendingBox.remove(); pendingBox = null; }
      return;
    }
    if (pendingBox) return;
    pendingBox = el("div", { class: "pending" }, [
      el("p", { text: "The agent wants to run this command. Approval is needed because " + pending.reason + "." }),
      el("pre", { text: pending.code }),
      el("div", { class: "row" }, [
        el("button", { class: "primary", text: "Approve and run", onclick: () => answer(true) }),
        el("button", { text: "Decline", onclick: () => answer(false) }),
      ]),
    ]);
    log.append(pendingBox);
    scrollDown();
  }

  async function poll() {
    if (!sessionId) return;
    try {
      const state = await api("agent/state?id=" + sessionId + "&since=" + seen);
      for (const event of state.events) show(event);
      seen += state.events.length;
      showPending(state.pending);
      showActivity(state);
      sendButton.disabled = state.running;
      stopButton.disabled = !state.running;
      if (!state.running) {
        clearInterval(timer);
        timer = null;
        showStatus();
      }
    } catch (err) {
      clearInterval(timer);
      timer = null;
      add("error", "Problem", el("div", { text: String(err.message || err) }));
      sendButton.disabled = false;
    }
  }

  async function send() {
    const text = input.value.trim();
    if ((!text && !attachments.count()) || sendButton.disabled) return;
    input.value = "";
    sendButton.disabled = true;
    const images = attachments.take();
    if (images.length) sentImages.push(images);
    try {
      const data = await api("agent/send", { id: sessionId, text: text, images: images });
      if (!data.ok) throw new Error(data.error);
      sessionId = data.id;
      stopButton.disabled = false;
      if (!timer) timer = setInterval(poll, 700);
      poll();
    } catch (err) {
      add("error", "Problem", el("div", { text: String(err.message || err) }));
      sendButton.disabled = false;
    }
  }

  sendButton.addEventListener("click", send);
  submitOnEnter(input, send);
  stopButton.addEventListener("click", () => api("agent/stop", { id: sessionId }));
  document.getElementById("clear").addEventListener("click", () => {
    if (timer) return;
    sessionId = null;
    seen = 0;
    log.textContent = "";
    showActivity({ running: false, outcome: "" });
    add("info", "Note", el("div", { text: "New task started." }));
  });
  approvals.addEventListener("change", async () => {
    if (approvals.value === "none" &&
        !window.confirm("Turn approvals off? The agent will then run every command, including ones that change or save the model, without asking.")) {
      const status = await api("status");
      approvals.value = status.approvals;
      return;
    }
    await api("config", { approvals: approvals.value });
  });
  api("status").then((status) => { approvals.value = status.approvals; });
  input.focus();
});
