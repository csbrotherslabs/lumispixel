(() => {
  "use strict";
  const drawer = document.getElementById("iw9-override-drawer");
  const opener = document.getElementById("iw9-open-override");
  if (drawer && opener && typeof drawer.showModal === "function") {
    opener.addEventListener("click", () => drawer.showModal());
    drawer.querySelectorAll("[data-close-drawer]").forEach(button => button.addEventListener("click", () => drawer.close()));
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
    const picker = form.querySelector("[data-iw9-plan-picker]");
    if (picker) {
      picker.hidden = false;
      picker.querySelectorAll("[data-plan-code]").forEach(button => button.addEventListener("click", () => {
        fields.plan.value = button.dataset.planCode;
        update();
      }));
    }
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
      if (picker) picker.querySelectorAll("[data-plan-code]").forEach(button => {
        const options = prices.filter(p => p.plan__code === button.dataset.planCode && p.currency === currency);
        const selectedPrice = options.find(p => p.billing_interval === interval) || options.find(p => p.billing_interval === "custom");
        button.setAttribute("aria-pressed", String(button.dataset.planCode === plan));
        button.querySelector("[data-plan-price]").textContent = selectedPrice ? selectedPrice.amount_cents === null ? "Custom catalog" : money(selectedPrice.amount_cents, currency) + " / " + (interval === "annual" ? "year" : "month") : "No matching price";
      });
      base.textContent = !plan ? "Select a plan" : price ? price.amount_cents === null ? "Custom catalog" : money(price.amount_cents, currency) : "No matching catalog price";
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
      note.textContent = !plan ? "Select a plan to preview pricing." : !valid ? "Choose valid catalog and pricing terms." : amount > 0 ?
        "Approved offer only; no paid access or payment collection." :
        "Zero-price access may activate on authorized execution. No payment collection.";
    }
    form.addEventListener("input", update);
    form.addEventListener("change", update);
    update();
  }
  const profileNav = document.querySelector("[data-iw9-profile-nav]");
  if (profileNav) {
    const links = Array.from(profileNav.querySelectorAll("a"));
    const panels = Array.from(document.querySelectorAll("[data-iw9-profile-panel]"));
    function activate() {
      const requested = location.hash.slice(1);
      const selected = panels.some(panel => panel.id === requested) ? requested :
        new URLSearchParams(location.search).has("cursor") ? "activity" : "overview";
      panels.forEach(panel => { panel.hidden = panel.id !== selected; });
      links.forEach(link => {
        if (link.hash === "#" + selected) link.setAttribute("aria-current", "page");
        else link.removeAttribute("aria-current");
      });
    }
    window.addEventListener("hashchange", activate);
    activate();
  }
  const currencyFilter = document.getElementById("iw9-live-currency");
  if (currencyFilter) {
    currencyFilter.closest("label").hidden = false;
    currencyFilter.addEventListener("change", () => {
      document.querySelectorAll("[data-iw9-currency]").forEach(card => {
        card.hidden = Boolean(currencyFilter.value && card.dataset.iw9Currency !== currencyFilter.value);
      });
    });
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
