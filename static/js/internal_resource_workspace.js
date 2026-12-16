(() => {
  "use strict";
  if (!("HTMLDialogElement" in window) || !HTMLDialogElement.prototype.showModal) return;
  document.querySelectorAll("[data-iw10-open]").forEach(button => {
    const drawer = document.getElementById(button.dataset.iw10Open);
    if (!(drawer instanceof HTMLDialogElement)) return;
    button.hidden = false;
    button.addEventListener("click", () => { if (!drawer.open) drawer.showModal(); });
    drawer.querySelectorAll("[data-iw10-close]").forEach(close => close.addEventListener("click", () => drawer.close()));
    drawer.addEventListener("click", event => { if (event.target === drawer) {
      const r = drawer.getBoundingClientRect();
      if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) drawer.close();
    } });
    drawer.addEventListener("close", () => button.focus());
    const fallback = button.nextElementSibling;
    if (fallback && fallback.hasAttribute("data-iw10-evidence-fallback")) fallback.hidden = true;
  });
})();
