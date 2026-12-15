(() => {
  "use strict";
  const drawer = document.getElementById("iw9-override-drawer");
  const opener = document.getElementById("iw9-open-override");
  if (drawer && opener && typeof drawer.showModal === "function") {
    opener.addEventListener("click", () => drawer.showModal());
    drawer.querySelector("[data-close-drawer]").addEventListener("click", () => drawer.close());
    drawer.addEventListener("click", event => { if (event.target === drawer) {
      const rect = drawer.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right ||
          event.clientY < rect.top || event.clientY > rect.bottom) drawer.close();
    }});
    drawer.addEventListener("close", () => opener.focus());
  }
  const filter = document.getElementById("iw9-directory-filters");
  const toggle = document.getElementById("iw9-filter-toggle");
  if (filter && toggle) {
    const mobile = window.matchMedia("(max-width: 480px)");
    const setOpen = open => {
      filter.hidden = !open;
      toggle.setAttribute("aria-expanded", String(open));
    };
    const resize = () => setOpen(!mobile.matches || filter.dataset.hasFilters === "true");
    resize();
    mobile.addEventListener("change", resize);
    toggle.addEventListener("click", () => setOpen(filter.hidden));
  }
})();
