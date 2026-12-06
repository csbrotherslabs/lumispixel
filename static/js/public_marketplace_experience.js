/* Local-only filtering of illustrative portfolios; no search or persistence. */
(() => {
    "use strict";
    const root = document.querySelector("[data-lpp-market]");
    if (!root) return;
    const filters = root.querySelector("[data-market-filters]");
    const buttons = Array.from(root.querySelectorAll("[data-market-category]"));
    const cards = Array.from(root.querySelectorAll("[data-market-card]"));
    const count = root.querySelector("[data-market-count]");
    if (!filters || !buttons.length || !cards.length || !count) return;

    let active = null;
    function select(category) {
        if (category === active) return;
        active = category;
        let visible = 0;
        cards.forEach(card => {
            card.hidden = category !== "all" && card.dataset.marketCard !== category;
            if (!card.hidden) visible += 1;
        });
        buttons.forEach(button => {
            button.setAttribute("aria-pressed", String(button.dataset.marketCategory === category));
        });
        count.textContent = visible + (visible === 1 ? " sample portfolio" : " sample portfolios");
    }
    buttons.forEach((button, index) => {
        button.addEventListener("click", () => select(button.dataset.marketCategory));
        button.addEventListener("keydown", event => {
            const offsets = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 };
            let next;
            if (event.key === "Home") next = 0;
            else if (event.key === "End") next = buttons.length - 1;
            else if (Object.prototype.hasOwnProperty.call(offsets, event.key)) {
                next = (index + offsets[event.key] + buttons.length) % buttons.length;
            } else return;
            event.preventDefault();
            buttons[next].focus();
            select(buttons[next].dataset.marketCategory);
        });
    });
    select("all");
    filters.hidden = false;
})();
