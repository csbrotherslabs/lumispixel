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
        if (control.hidden === visible) control.hidden = !visible;
        if (control.classList.contains("show") !== visible) control.classList.toggle("show", visible);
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
    // The subset has one unconditional glyph rule per class. Read its
    // inventory once instead of resolving pseudo-element styles for every
    // repeated icon (including hidden desktop/mobile duplicates).
    const known = new Set();
    try {
        for (const rule of subset.sheet.cssRules) {
            const match = rule.selectorText?.match(/^html:not\(\[data-lpp-icon-fallback\]\) \.(bi-[\w-]+)::before$/);
            if (match && rule.style?.getPropertyValue("--lpp-icon-shape").trim()) known.add(match[1]);
        }
    } catch (_) {
        // Cross-origin/inaccessible CSSOM: retain the original computed-style check.
    }
    const glyphs = value => (value || "").split(/\s+/).filter(token => token.startsWith("bi-")).sort().join(" ");
    function restore() {
        if (loading) return;
        loading = true;
        const full = document.createElement("link");
        full.rel = "stylesheet";
        full.href = subset.dataset.fallbackHref;
        full.onload = () => {
            document.documentElement.setAttribute("data-lpp-icon-fallback", "");
            // The icon rules are gated by html:not([data-lpp-icon-fallback]).
            // Do not disable the stylesheet: it also contains fonts and foundation CSS.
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
            if ([...el.classList].some(token => known.has(token))) continue;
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
                // Hover/state/layout class changes cannot introduce a new glyph.
                if (glyphs(record.oldValue) !== glyphs(record.target.getAttribute("class")) &&
                    record.target.matches(selector)) inspect(record.target);
            } else {
                for (const node of record.addedNodes) inspect(node);
            }
            if (loading) break;
        }
    });
    observer.observe(document.body, {subtree:true, childList:true, attributes:true, attributeOldValue:true, attributeFilter:["class"]});
    inspect(document.body);
})();
