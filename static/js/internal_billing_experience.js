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
    // Direct directory actions enter the same governed subscription drawer.
    // The server only renders it for an eligible subscription.
    if (new URLSearchParams(window.location.search).get("request") === "upgrade") {
      drawer.showModal();
    }
  }
  const catalog = document.getElementById("iw9-commercial-prices");
  if (drawer && catalog) {
    const prices = JSON.parse(catalog.textContent);
    const form = drawer.querySelector("form");
    const fields = form.elements;
    const base = document.getElementById("iw9-base-preview");
    const agreed = document.getElementById("iw9-agreed-preview");
    const note = document.getElementById("iw9-price-note");
    const money = (cents, currency) => new Intl.NumberFormat("en", {style: "currency", currency}).format(cents / 100);
    const cents = input => input.value === "" || !input.validity.valid ? null : Math.round(Number(input.value) * 100);
    function update() {
      const mode = fields.pricing_mode.value;
      const interval = fields.billing_interval.value;
      const currency = fields.currency.value;
      const plan = fields.plan.value;
      const choices = prices.filter(p => p.plan__code === plan && (p.billing_interval === interval || p.billing_interval === "custom"));
      const price = choices.find(p => p.currency === currency && p.billing_interval === interval) ||
                    choices.find(p => p.currency === currency && p.billing_interval === "custom");
      for (const wrapper of form.querySelectorAll("[data-pricing-field]")) {
        const selected = wrapper.dataset.pricingField === mode;
        wrapper.hidden = !selected;
        const field = wrapper.querySelector("input");
        field.disabled = !selected;
        field.required = selected;
      }
      for (const option of fields.duration_months.options) {
        option.disabled = interval === "annual" && Number(option.value) % 12 !== 0;
      }
      if (fields.duration_months.selectedOptions[0]?.disabled) fields.duration_months.value = "12";
      base.textContent = price ? price.amount_cents === null ? "Custom catalog" : money(price.amount_cents, currency) : "No matching catalog price";
      let amount = null;
      if (price) {
        const value = price.amount_cents;
        if (mode === "standard") amount = value;
        if (mode === "complimentary") amount = 0;
        if (mode === "custom") amount = cents(fields.custom_price);
        if (mode === "percent" && value !== null && cents(fields.discount_percent) !== null)
          amount = Math.round(value * (10000 - cents(fields.discount_percent)) / 10000);
        if (mode === "fixed" && value !== null && cents(fields.fixed_discount) !== null)
          amount = value - cents(fields.fixed_discount);
      }
      const valid = price && amount !== null && amount >= 0 && amount <= 2147483647 &&
        (plan === "free" ? amount === 0 : amount > 0 || mode === "complimentary");
      agreed.textContent = valid ? money(amount, currency) : "—";
      note.textContent = !valid ? "Choose valid catalog and pricing terms." : amount > 0 ?
        "Approved offer only; no paid access or payment collection." :
        "Zero-price access may activate on authorized execution. No payment collection.";
    }
    form.addEventListener("input", update);
    form.addEventListener("change", update);
    update();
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
