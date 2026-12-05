(() => {
  const switchers = [...document.querySelectorAll("[data-workspace-switcher]")];
  for (const item of switchers) {
    item.addEventListener("toggle", () => {
      if (item.open) for (const other of switchers) if (other !== item) other.open = false;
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
