(() => {
  const switchers = [...document.querySelectorAll("[data-workspace-switcher]")];
  for (const item of switchers) {
    item.addEventListener("toggle", () => {
      if (item.open) for (const other of switchers) if (other !== item) other.open = false;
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
