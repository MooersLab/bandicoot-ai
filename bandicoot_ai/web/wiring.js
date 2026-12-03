"use strict";
document.addEventListener("DOMContentLoaded", async () => {
  const holder = document.getElementById("providers");
  const saved = document.getElementById("saved");
  let config = await api("config");

  function field(name, key, label, type, placeholder) {
    const id = name + "__" + key;
    const input = el("input", {
      type: type || "text", id: id, class: "mono",
      placeholder: placeholder || "", autocomplete: "off", spellcheck: "false",
    });
    if (key !== "api_key") input.value = config.providers[name][key] || "";
    return [el("label", { for: id, text: label }), input];
  }

  function build() {
    holder.textContent = "";
    for (const select of ["chat_provider", "agent_provider"]) {
      const node = document.getElementById(select);
      node.textContent = "";
      for (const [name, prov] of Object.entries(config.providers)) {
        node.append(el("option", { value: name, text: prov.label }));
      }
      node.value = config[select];
    }
    document.getElementById("approvals").value = config.approvals;
    document.getElementById("max_steps").value = config.max_steps;
    document.getElementById("request_timeout").value = config.request_timeout;
    document.getElementById("autostart").checked = config.autostart;

    for (const [name, prov] of Object.entries(config.providers)) {
      const grid = el("div", { class: "grid" });
      if ("base_url" in prov) grid.append(...field(name, "base_url", "Server address"));
      if ("binary" in prov) {
        grid.append(...field(name, "binary", "Path to claude",
          config.claude_found ? "found: " + config.claude_found : "not found on PATH; give the full path"));
      }
      if ("api_key" in prov) {
        const hint = prov.has_key ? "a key is stored; type to replace it"
          : (prov.env_key_present ? "using $" + prov.api_key_env : "paste an API key");
        grid.append(...field(name, "api_key", "API key", "password", hint));
        grid.append(...field(name, "api_key_env", "or environment variable"));
      }
      const modelParts = field(name, "model", "Model", "text",
        prov.kind === "claude_code" ? "empty uses the Claude Code default" : "model name");
      const listId = name + "__models";
      modelParts[1].setAttribute("list", listId);
      grid.append(modelParts[0], el("div", {}, [modelParts[1], el("datalist", { id: listId })]));

      const note = el("span", { class: "note" });
      const listButton = el("button", { text: "List models", onclick: async () => {
        note.className = "note"; note.textContent = "asking...";
        try {
          await save(true);
          const data = await api("models", { provider: name });
          if (!data.ok) throw new Error(data.error);
          const list = document.getElementById(listId);
          list.textContent = "";
          for (const model of data.models) list.append(el("option", { value: model }));
          note.textContent = data.models.length + " model(s) found; pick one in the Model box.";
          note.className = "note good";
        } catch (err) { note.textContent = String(err.message || err); note.className = "note bad"; }
      } });
      const testButton = el("button", { text: "Test", onclick: async () => {
        note.className = "note"; note.textContent = "testing...";
        try {
          await save(true);
          const data = await api("test", { provider: name });
          if (!data.ok) throw new Error(data.error);
          note.textContent = "Working. The model replied: " + data.reply;
          note.className = "note good";
        } catch (err) { note.textContent = String(err.message || err); note.className = "note bad"; }
      } });
      holder.append(el("div", { class: "card" }, [
        el("h2", { text: prov.label }), grid,
        el("div", { class: "row" }, [listButton, testButton, note]),
      ]));
    }
  }

  async function save(quiet) {
    const changes = {
      chat_provider: document.getElementById("chat_provider").value,
      agent_provider: document.getElementById("agent_provider").value,
      approvals: document.getElementById("approvals").value,
      max_steps: document.getElementById("max_steps").value,
      request_timeout: document.getElementById("request_timeout").value,
      autostart: document.getElementById("autostart").checked,
      providers: {},
    };
    for (const name of Object.keys(config.providers)) {
      const entry = {};
      for (const key of ["base_url", "binary", "api_key", "api_key_env", "model"]) {
        const input = document.getElementById(name + "__" + key);
        if (input) entry[key] = input.value;
      }
      changes.providers[name] = entry;
    }
    const data = await api("config", changes);
    config = Object.assign(data.config, { claude_found: config.claude_found });
    if (!quiet) {
      build();
      saved.textContent = "Saved.";
      setTimeout(() => { saved.textContent = ""; }, 2500);
      showStatus();
    }
  }

  document.getElementById("save").addEventListener("click", () => save(false));
  build();
});
