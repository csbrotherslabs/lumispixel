/* Mobile Business Hub tool disclosure. Desktop and no-script retain all links. */
(() => {
    "use strict";
    const grid = document.querySelector("[data-lpp-business-hub] .lpp-products__platform-tools");
    if (!grid) return;
    const toggle = grid.querySelector("[data-hub-tools-toggle]");
    const label = toggle && toggle.querySelector("[data-hub-toggle-label]");
    const icon = toggle && toggle.querySelector("i");
    if (!toggle || !label || !icon) return;
    const setExpanded = (expanded) => {
        grid.dataset.hubExpanded = String(expanded);
        toggle.setAttribute("aria-expanded", String(expanded));
        label.textContent = expanded ? "Show less" : "View 7 more";
        icon.classList.toggle("bi-chevron-down", !expanded);
        icon.classList.toggle("bi-chevron-up", expanded);
    };
    toggle.addEventListener("click", () => setExpanded(toggle.getAttribute("aria-expanded") !== "true"));
    setExpanded(false);
})();
