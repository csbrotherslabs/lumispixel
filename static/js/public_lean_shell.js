/* HP12: no legacy plugin dependencies for the modern public pages. */
(() => {
    "use strict";
    const control = document.querySelector("[data-lpp-back-to-top]");
    if (!control) return;
    const link = control.querySelector("a");
    const motion = window.matchMedia("(prefers-reduced-motion: reduce)");
    let scheduled = false;
    function update() {
        scheduled = false;
        // Never hide a keyboard-focused control while the user is on it.
        const visible = window.scrollY > 800 || control.contains(document.activeElement);
        control.hidden = !visible;
        control.classList.toggle("show", visible);
    }
    function schedule() {
        if (!scheduled) {
            scheduled = true;
            requestAnimationFrame(update);
        }
    }
    window.addEventListener("scroll", schedule, {passive: true});
    control.addEventListener("focusout", schedule);
    link.addEventListener("click", event => {
        event.preventDefault();
        const main = document.getElementById("main-content");
        if (main) main.focus({preventScroll: true});
        window.scrollTo({top: 0, behavior: motion.matches ? "instant" : "smooth"});
    });
    update();
})();
