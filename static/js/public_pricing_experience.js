/* HP9: switch between server-rendered catalog values, never initiate billing. */
(() => {
    "use strict";
    document.querySelectorAll("[data-lpp-pricing]").forEach(root => {
        const toggle = root.querySelector("[data-pricing-toggle]");
        const buttons = Array.from(root.querySelectorAll("[data-billing-option]"));
        const prices = root.querySelectorAll("[data-plan-price]");
        const savings = root.querySelectorAll("[data-plan-savings]");
        const status = root.querySelector("[data-pricing-status]");
        const announcement = root.querySelector("[data-pricing-announcement]");
        if (!toggle || !buttons.length || !status) return;

        function select(mode, announce = true) {
            buttons.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.billingOption === mode)));
            prices.forEach(price => {
                price.textContent = mode === "annual" ? price.dataset.annualCopy : price.dataset.monthlyCopy;
            });
            savings.forEach(note => { note.hidden = mode !== "annual"; });
            status.textContent = mode === "annual" ? "Annual pricing shown · USD" : "Monthly pricing shown · USD";
            if (announce && announcement) {
                const summaries = Array.from(prices, price => {
                    const card = price.closest("[data-pricing-plan]");
                    return card.querySelector("h3").textContent + ": " + price.textContent;
                });
                announcement.textContent = status.textContent + ". " + summaries.join(". ");
            }
        }
        buttons.forEach((button, index) => {
            button.addEventListener("click", () => select(button.dataset.billingOption));
            button.addEventListener("keydown", event => {
                let next;
                if (event.key === "Home") next = 0;
                else if (event.key === "End") next = buttons.length - 1;
                else if (event.key === "ArrowLeft" || event.key === "ArrowUp") next = (index - 1 + buttons.length) % buttons.length;
                else if (event.key === "ArrowRight" || event.key === "ArrowDown") next = (index + 1) % buttons.length;
                else return;
                event.preventDefault();
                buttons[next].focus();
                select(buttons[next].dataset.billingOption);
            });
        });
        select("monthly", false);
        toggle.hidden = false;
    });
    // Links to the comparison should expose its contents, not just its heading.
    if (window.location.hash === "#pricing-comparison") {
        const comparison = document.getElementById("pricing-comparison");
        if (comparison) comparison.open = true;
    }
})();
