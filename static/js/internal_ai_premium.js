(() => {
  "use strict";
  // Keep technical details available without native dialog support.
  document.querySelectorAll(".ai-evidence-row").forEach(row => {
    const trigger = row.querySelector("[data-iw10-open]");
    const fallback = row.querySelector(".ai-evidence-fallback");
    if (trigger && !trigger.hidden && fallback) fallback.hidden = true;
  });
})();
