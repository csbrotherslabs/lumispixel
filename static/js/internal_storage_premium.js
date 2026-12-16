(() => {
  "use strict";
  // Shared drawer script provides native modal, focus restoration and backdrop handling.
  document.querySelectorAll(".st-evidence-row").forEach(row => {
    const button = row.querySelector("[data-iw10-open]");
    const fallback = row.querySelector(".st-evidence-fallback");
    if (button && !button.hidden && fallback) fallback.hidden = true;
  });
  const opener = document.querySelector("[data-st-auto-open]");
  if (opener && !opener.hidden) {
    const fallback = document.querySelector(".st-fallback");
    if (fallback) fallback.hidden = true;
    opener.click();
  }
})();
