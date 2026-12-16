(() => {
  "use strict";
  // The shared native drawer handler runs first; retain the disclosure if unsupported.
  document.querySelectorAll(".credit-management .cm-card").forEach(card => {
    const trigger = card.querySelector("[data-iw10-open]");
    const fallback = card.querySelector(".cm-fallback");
    if (trigger && !trigger.hidden && fallback) fallback.hidden = true;
  });
})();
