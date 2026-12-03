// Shared helpers for the Bandicoot AI panels.
"use strict";

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const response = await fetch("/api/" + path, options);
  let data;
  try {
    data = await response.json();
  } catch (err) {
    throw new Error("Bandicoot sent an unreadable reply (" + response.status + ")");
  }
  if (!response.ok) {
    throw new Error(data.error || ("HTTP " + response.status));
  }
  return data;
}

function el(tag, attrs, children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (key === "class") node.className = value;
    else if (key === "text") node.textContent = value;
    else if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else node.setAttribute(key, value);
  }
  for (const child of children || []) {
    node.append(child);
  }
  return node;
}

function resultText(result) {
  const parts = [];
  if (result.output) parts.push(result.output.replace(/\s+$/, ""));
  if (result.ok) {
    if (result.repr) parts.push("=> " + result.repr);
    if (!parts.length) parts.push("(no output)");
  } else {
    parts.push(result.error || "error");
  }
  return parts.join("\n");
}

// Run a code block in Bandicoot and show the output under it.
async function runBlock(code, lang, pre, button) {
  button.disabled = true;
  let out = pre.nextElementSibling;
  if (!out || !out.classList.contains("out")) {
    out = el("pre", { class: "out" });
    pre.after(out);
  }
  out.textContent = "running...";
  try {
    const result = await api("eval", { lang: lang, code: code });
    out.textContent = resultText(result);
    out.classList.toggle("bad", !result.ok);
  } catch (err) {
    out.textContent = String(err.message || err);
    out.classList.add("bad");
  }
  button.disabled = false;
}

// Render model text: prose stays text, fenced blocks become <pre> with an
// optional Run button for Python and Scheme.
function renderRich(target, text, withRun) {
  const pattern = /```([A-Za-z0-9_+-]*)[^\n]*\n([\s\S]*?)(```|$)/g;
  let last = 0;
  let match;
  while ((match = pattern.exec(text)) !== null) {
    const before = text.slice(last, match.index).trim();
    if (before) target.append(el("div", { text: before }));
    const lang = match[1].toLowerCase();
    const code = match[2].replace(/\s+$/, "");
    const pre = el("pre", { text: code });
    target.append(pre);
    const runLang = ["python", "py", "coot"].includes(lang) ? "python"
      : (["scheme", "scm", "guile", "lisp"].includes(lang) ? "scheme" : "");
    if (withRun && runLang) {
      const button = el("button", { class: "small", text: "Run in Bandicoot" });
      button.addEventListener("click", () => runBlock(code, runLang, pre, button));
      target.append(el("div", { class: "row" }, [button]));
    }
    last = pattern.lastIndex;
  }
  const rest = text.slice(last).trim();
  if (rest) target.append(el("div", { text: rest }));
}

// Image attachments: paste into the message box, pick files, drag and drop,
// or capture the Bandicoot view. Images are shrunk in the browser first.
function makeAttachments(textarea) {
  const tray = document.getElementById("tray");
  const fileInput = document.getElementById("file");
  const footer = document.querySelector("footer");
  const limit = 4;
  let images = [];

  function redraw() {
    tray.textContent = "";
    images.forEach((image, index) => {
      const remove = el("button", { type: "button", title: "Remove", text: "x" });
      remove.addEventListener("click", () => { images.splice(index, 1); redraw(); });
      tray.append(el("div", { class: "thumb" }, [
        el("img", { src: "data:" + image.media_type + ";base64," + image.data, alt: "attached image" }),
        remove,
      ]));
    });
  }

  function push(image) {
    if (images.length >= limit) {
      window.alert("At most " + limit + " images can be attached to one message.");
      return;
    }
    images.push(image);
    redraw();
  }

  async function addBlob(blob) {
    if (!blob || !blob.type.startsWith("image/")) return;
    try {
      const bitmap = await createImageBitmap(blob);
      const scale = Math.min(1, 1568 / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(bitmap.width * scale);
      canvas.height = Math.round(bitmap.height * scale);
      canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      const url = canvas.toDataURL("image/jpeg", 0.9);
      push({ media_type: "image/jpeg", data: url.slice(url.indexOf(",") + 1) });
    } catch (err) {
      window.alert("That image could not be read.");
    }
  }

  textarea.addEventListener("paste", (event) => {
    const items = Array.from((event.clipboardData || {}).items || []);
    const found = items.filter((item) => item.kind === "file" && item.type.startsWith("image/"));
    if (!found.length) return;
    event.preventDefault();
    found.forEach((item) => addBlob(item.getAsFile()));
  });
  document.getElementById("attach").addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => {
    Array.from(fileInput.files).forEach(addBlob);
    fileInput.value = "";
  });
  footer.addEventListener("dragover", (event) => { event.preventDefault(); footer.classList.add("dragging"); });
  footer.addEventListener("dragleave", () => footer.classList.remove("dragging"));
  footer.addEventListener("drop", (event) => {
    event.preventDefault();
    footer.classList.remove("dragging");
    Array.from(event.dataTransfer.files).forEach(addBlob);
  });
  const snapButton = document.getElementById("snapshot");
  snapButton.addEventListener("click", async () => {
    snapButton.disabled = true;
    try {
      const data = await api("snapshot", {});
      if (!data.ok) throw new Error(data.error);
      push(data.image);
    } catch (err) {
      window.alert(String(err.message || err));
    }
    snapButton.disabled = false;
  });

  return {
    take() { const out = images; images = []; redraw(); return out; },
    count() { return images.length; },
  };
}

function imageNodes(images) {
  return (images || []).map((image) => el("img", {
    class: "shot", alt: "attached image",
    src: "data:" + image.media_type + ";base64," + image.data,
  }));
}

function scrollDown() {
  const main = document.querySelector("main");
  main.scrollTop = main.scrollHeight;
}

async function showStatus() {
  const slot = document.querySelector("header .status");
  if (!slot) return;
  try {
    const status = await api("status");
    const mols = (status.state.molecules || []).length;
    slot.textContent = mols + " molecule" + (mols === 1 ? "" : "s") +
      " loaded | chat: " + status.chat_provider +
      " | agent: " + status.agent_provider;
  } catch (err) {
    slot.textContent = "Bandicoot is not answering";
  }
}

function submitOnEnter(textarea, send) {
  textarea.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      send();
    }
  });
}

document.addEventListener("DOMContentLoaded", showStatus);
