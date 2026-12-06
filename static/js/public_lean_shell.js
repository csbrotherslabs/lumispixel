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

/* Restore the original icon font if an unsupported/dynamic icon is encountered. */
(() => {
    "use strict";
    const subset = document.querySelector("link[data-public-icons]");
    if (!subset) return;
    const selector = '[class^="bi-"], [class*=" bi-"]';
    let loading = false, observer;
    function restore() {
        if (loading) return;
        loading = true;
        const full = document.createElement("link");
        full.rel = "stylesheet";
        full.href = subset.dataset.fallbackHref;
        full.onload = () => {
            document.documentElement.setAttribute("data-lpp-icon-fallback", "");
            subset.disabled = true;
            observer?.disconnect();
        };
        full.onerror = () => { loading = false; full.remove(); };
        document.head.append(full);
    }
    function inspect(root) {
        if (loading || root.nodeType !== 1) return;
        const elements = [...root.querySelectorAll(selector)];
        if (root.matches(selector)) elements.push(root);
        for (const el of elements) {
            if (!getComputedStyle(el, "::before").getPropertyValue("--lpp-icon-shape").trim()) {
                restore();
                break;
            }
        }
    }
    if (!CSS.supports("mask-image", "none") && !CSS.supports("-webkit-mask-image", "none")) {
        restore();
        return;
    }
    observer = new MutationObserver(records => {
        for (const record of records) {
            if (record.type === "attributes") {
                if (record.target.matches(selector)) inspect(record.target);
            } else {
                for (const node of record.addedNodes) inspect(node);
            }
            if (loading) break;
        }
    });
    observer.observe(document.body, {subtree:true, childList:true, attributes:true, attributeFilter:["class"]});
    inspect(document.body);
})();
