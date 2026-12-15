(() => {
  "use strict";
  // Keep technical details available without native dialog support.
  document.querySelectorAll(".ai-evidence-row").forEach(row => {
    const trigger = row.querySelector("[data-iw10-open]");
    const fallback = row.querySelector(".ai-evidence-fallback");
    if (trigger && !trigger.hidden && fallback) fallback.hidden = true;
  });
})();

(() => {
  "use strict";
  // The shared native drawer handler runs first; retain the disclosure if unsupported.
  document.querySelectorAll(".credit-management .cm-card").forEach(card => {
    const trigger = card.querySelector("[data-iw10-open]");
    const fallback = card.querySelector(".cm-fallback");
    if (trigger && !trigger.hidden && fallback) fallback.hidden = true;
  });
})();
