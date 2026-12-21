(() => {
  const switchers = [...document.querySelectorAll("[data-workspace-switcher]")];
  const fallbacks = new WeakMap();
  const pending = new WeakMap();
  async function loadInternalOptions(item) {
    const url = item.dataset.workspaceOptionsUrl;
    if (!url || item.dataset.workspaceLoading === "true" || item.dataset.workspaceLoaded === "true") return;
    const status = item.querySelector("[data-workspace-status]");
    const options = item.querySelector("[data-workspace-options]");
    if (!options || !status) return;
    const controller = new AbortController();
    pending.set(item, controller);
    item.dataset.workspaceLoading = "true";
    options.setAttribute("aria-busy", "true");
    status.textContent = "Loading your workspaces…";
    try {
      const response = await fetch(url, {credentials: "same-origin", cache: "no-store", redirect: "error", signal: controller.signal});
      if (!response.ok) throw new Error("Workspace options unavailable");
      const html = new DOMParser().parseFromString(await response.text(), "text/html");
      const next = html.querySelector("[data-workspace-options]");
      if (!next) throw new Error("Invalid workspace options response");
      if (pending.get(item) !== controller || !item.open) return;
      // Django renders escaped, authenticated same-origin markup. No scripts
      // from the response are executed. Keep the user's keyboard focus stable.
      const active = options.contains(document.activeElement);
      options.replaceChildren(...Array.from(next.childNodes));
      if (active) item.querySelector("summary").focus();
      item.dataset.workspaceLoaded = "true";
      status.textContent = "";
    } catch (_) {
      if (pending.get(item) === controller && item.open) {
        status.textContent = "Could not load workspaces. Use the homepage link or reopen to retry.";
      }
    } finally {
      if (pending.get(item) === controller) {
        options.removeAttribute("aria-busy");
        delete item.dataset.workspaceLoading;
        pending.delete(item);
      }
    }
  }
  for (const item of switchers) {
    const initial = item.querySelector("[data-workspace-options]");
    if (item.dataset.workspaceOptionsUrl && initial) {
      fallbacks.set(item, initial.cloneNode(true));
    }
    item.addEventListener("toggle", () => {
      if (item.open) {
        for (const other of switchers) if (other !== item) other.open = false;
        loadInternalOptions(item);
      } else {
        // Discard stale choices and abort unfinished work on closing.
        pending.get(item)?.abort();
        pending.delete(item);
        delete item.dataset.workspaceLoaded;
        delete item.dataset.workspaceLoading;
        const original = fallbacks.get(item);
        if (original && initial) {
          initial.replaceChildren(...Array.from(original.cloneNode(true).childNodes));
          initial.removeAttribute("aria-busy");
          item.querySelector("[data-workspace-status]").textContent = "";
        }
      }
    });
    item.addEventListener("keydown", (event) => {
      if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
      const trigger = item.querySelector("summary");
      const options = [...item.querySelectorAll(".lp-switcher__option")];
      if (!options.length) return;
      if (event.target === trigger && ["ArrowDown", "ArrowUp"].includes(event.key)) {
        event.preventDefault();
        item.open = true;
        options[event.key === "ArrowDown" ? 0 : options.length - 1].focus();
        return;
      }
      const index = options.indexOf(event.target);
      if (!item.open || index < 0) return;
      event.preventDefault();
      const next = event.key === "Home" ? 0 : event.key === "End" ? options.length - 1 :
        (index + (event.key === "ArrowDown" ? 1 : -1) + options.length) % options.length;
      options[next].focus();
    });
  }
  document.addEventListener("click", (event) => {
    for (const item of switchers) if (item.open && !item.contains(event.target)) item.open = false;
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    for (const item of switchers) if (item.open) {
      item.open = false;
      item.querySelector("summary").focus();
    }
  });
  const search = document.querySelector(".lpw-global-search");
  if (search) search.addEventListener("click", () => search.querySelector("input")?.focus());
})();
