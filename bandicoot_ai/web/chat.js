"use strict";
document.addEventListener("DOMContentLoaded", () => {
  const log = document.getElementById("log");
  const input = document.getElementById("input");
  const sendButton = document.getElementById("send");
  let messages = [];
  const attachments = makeAttachments(input);

  function add(kind, who, text, rich) {
    const box = el("div", { class: "msg " + kind }, [el("span", { class: "who", text: who })]);
    if (rich) renderRich(box, text, true);
    else box.append(el("div", { text: text }));
    log.append(box);
    scrollDown();
    return box;
  }

  async function send() {
    const text = input.value.trim();
    if ((!text && !attachments.count()) || sendButton.disabled) return;
    input.value = "";
    const images = attachments.take();
    add("user", "You", text || "(image)", false).append(...imageNodes(images));
    messages.push({ role: "user", content: text, images: images });
    sendButton.disabled = true;
    const waiting = add("info", "Chatbot", "thinking...", false);
    try {
      const data = await api("chat", {
        messages: messages,
        include_state: document.getElementById("state").checked,
      });
      waiting.remove();
      if (data.ok) {
        messages.push({ role: "assistant", content: data.reply });
        add("assistant", "Chatbot", data.reply, true);
      } else {
        messages.pop();
        add("error", "Problem", data.error + "\nCheck the Wiring page.", false);
      }
    } catch (err) {
      waiting.remove();
      messages.pop();
      add("error", "Problem", String(err.message || err), false);
    }
    sendButton.disabled = false;
    input.focus();
  }

  sendButton.addEventListener("click", send);
  submitOnEnter(input, send);
  document.getElementById("clear").addEventListener("click", () => {
    messages = [];
    log.textContent = "";
    add("info", "Chatbot", "New chat started.", false);
  });
  input.focus();
});
