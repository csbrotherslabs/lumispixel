(() => {
  const root = document.querySelector(".lp-professional");
  if (!root) return;
  const account = root.querySelector("[data-pro-account]");
  document.addEventListener("click", e => { if (account?.open && !account.contains(e.target)) account.open = false; });
  account?.addEventListener("keydown", e => { if (e.key === "Escape" && account.open) { account.open = false; account.querySelector("summary").focus(); } });
  root.querySelectorAll("[data-pro-confirm-delete]").forEach(button => {
    button.form?.addEventListener("submit", e => {
      if (!window.confirm("Delete this personal time block?")) e.preventDefault();
    });
  });
  if (typeof HTMLDialogElement === "undefined" || !HTMLDialogElement.prototype.showModal) return;
  const dialogs = new Map();
  let opener = null;
  const wire = dialog => {
    dialog.addEventListener("click", e => {
      if (e.target.closest("[data-pro-close]") || e.target === dialog) dialog.close();
    });
    dialog.addEventListener("close", () => { if (opener) opener.focus(); opener = null; });
  };
  root.querySelectorAll("[data-pro-drawer]").forEach(panel => {
    const id = panel.id;
    const dialog = document.createElement("dialog");
    dialog.className = "lp-pro-drawer";
    dialog.setAttribute("aria-labelledby", panel.getAttribute("aria-labelledby"));
    const close = document.createElement("button");
    close.type = "button"; close.className = "lp-pro-drawer-close"; close.dataset.proClose = "";
    close.setAttribute("aria-label", "Close panel"); close.textContent = "×";
    panel.before(dialog); dialog.append(close, panel);
    dialogs.set(id, dialog); wire(dialog);
  });
  const open = (id, trigger) => {
    const dialog = dialogs.get(id);
    if (!dialog || dialog.open) return false;
    opener = trigger || null;
    dialog.showModal(); return true;
  };
  root.querySelectorAll("[data-pro-open]").forEach(link => link.addEventListener("click", e => {
    if (open(link.dataset.proOpen, link)) e.preventDefault();
  }));
  const initial = root.querySelector("[data-pro-default-drawer]")?.dataset.proDefaultDrawer || location.hash.slice(1);
  if (initial && dialogs.has(initial)) {
    const trigger = root.querySelector('[data-pro-open="' + initial + '"]');
    const error = root.querySelector("[data-pro-error]");
    if (error && root.querySelector("[data-pro-default-drawer]")?.dataset.proDefaultDrawer === initial) {
      const copy = error.cloneNode(true); copy.removeAttribute("data-pro-error"); dialogs.get(initial).prepend(copy);
    }
    open(initial, trigger);
  }
  const preview = root.querySelector("#assignment-preview");
  if (preview) {
    wire(preview);
    root.querySelectorAll("[data-pro-preview]").forEach(link => link.addEventListener("click", e => {
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      ["title","studio","kind","date","status"].forEach(key => { preview.querySelector("[data-preview-" + key + "]").textContent = link.dataset[key]; });
      preview.querySelector("[data-preview-url]").href = link.href;
      opener = link; preview.showModal();
    }));
  }
})();
