/* Mobile-only marketing overview disclosure, progressively enhanced. */
(() => {
    "use strict";
    document.querySelectorAll("[data-marketing-disclosure]").forEach((grid) => {
        const toggle = grid.querySelector("[data-marketing-toggle]");
        const label = toggle && toggle.querySelector("[data-marketing-toggle-label]");
        const icon = toggle && toggle.querySelector("i");
        const count = grid.querySelectorAll("[data-marketing-extra]").length;
        if (!toggle || !label || !icon || !count) return;
        const collapsedLabel = "View " + count + " more";
        const setExpanded = (expanded) => {
            grid.dataset.marketingExpanded = String(expanded);
            toggle.setAttribute("aria-expanded", String(expanded));
            label.textContent = expanded ? "Show less" : collapsedLabel;
            icon.classList.toggle("bi-chevron-down", !expanded);
            icon.classList.toggle("bi-chevron-up", expanded);
        };
        toggle.addEventListener("click", () => setExpanded(toggle.getAttribute("aria-expanded") !== "true"));
        setExpanded(false);
    });
})();
