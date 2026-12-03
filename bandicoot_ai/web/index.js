"use strict";
document.addEventListener("DOMContentLoaded", async () => {
  const slot = document.getElementById("molecules");
  try {
    const status = await api("status");
    const mols = status.state.molecules || [];
    slot.textContent = "";
    if (!mols.length) {
      slot.textContent = "Nothing is loaded yet.";
      return;
    }
    const table = el("table");
    table.append(el("tr", {}, [el("th", { text: "No." }), el("th", { text: "Type" }), el("th", { text: "Name" })]));
    for (const mol of mols) {
      table.append(el("tr", {}, [el("td", { text: String(mol.imol) }),
        el("td", { text: mol.type }), el("td", { text: mol.name })]));
    }
    slot.append(table);
  } catch (err) {
    slot.textContent = String(err.message || err);
  }
});
