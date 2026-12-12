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
    // The server-rendered control starts hidden. Reading scrollY in the
    // deferred script can force pending style/layout work before first paint.
    // Let initial layout settle; scroll/focus events still schedule immediately,
    // and pageshow covers restored history positions (including BFCache).
    window.addEventListener("pageshow", schedule);
    requestAnimationFrame(schedule);
})();

/* Restore the original icon font if an unsupported/dynamic icon is encountered. */
(() => {
    "use strict";
    const subset = document.querySelector("link[data-public-icons]");
    if (!subset) return;
    const selector = '[class*="bi-"]';
    let loading = false, observer;
    // Keep in sync with public_icons.css (enforced by a source guardrail).
    // Do not materialize CSSOM rules or their SVG data URLs on initial render.
    const known = new Set([
        "bi-arrow-left", "bi-arrow-right", "bi-arrow-up-right", "bi-bag",
        "bi-bell", "bi-calendar-check", "bi-calendar3", "bi-camera",
        "bi-camera2", "bi-card-list", "bi-chat", "bi-chat-dots",
        "bi-check-circle", "bi-check-circle-fill", "bi-check2", "bi-check2-all",
        "bi-check2-circle", "bi-chevron-down", "bi-chevron-expand", "bi-chevron-left",
        "bi-chevron-right", "bi-chevron-up", "bi-circle-fill", "bi-clock-history",
        "bi-command", "bi-compass", "bi-credit-card", "bi-diagram-3",
        "bi-download", "bi-envelope", "bi-eye", "bi-eye-slash",
        "bi-file-earmark-text", "bi-geo-alt", "bi-globe", "bi-grid",
        "bi-grid-1x2", "bi-heart", "bi-heart-fill", "bi-image",
        "bi-images", "bi-info-circle", "bi-layers", "bi-lock",
        "bi-palette", "bi-people", "bi-person-bounding-box", "bi-person-check",
        "bi-person-circle", "bi-person-heart", "bi-person-workspace", "bi-phone",
        "bi-receipt", "bi-search", "bi-shield-check", "bi-shield-lock",
        "bi-sliders", "bi-stars", "bi-window", "bi-x-lg",
        "bi-person", "bi-gear", "bi-building", "bi-question-circle", "bi-box-arrow-right",
    ]);
    const subsetReady = Boolean(subset.sheet && !subset.disabled && !subset.sheet.disabled);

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

    function inspectIcon(el) {
        if (loading || !el.isConnected) return;
        let hasGlyph = false;
        for (const token of el.classList) {
            if (!token.startsWith("bi-")) continue;
            hasGlyph = true;
            if (subsetReady && known.has(token)) return;
        }
        // Only exceptional glyphs (or a failed subset stylesheet) need a
        // style lookup. Custom CSS glyphs still work without the font.
        if (hasGlyph && !getComputedStyle(el, "::before").getPropertyValue("--lpp-icon-shape").trim()) {
            restore();
        }
    }

    function inspectTree(root) {
        if (loading || root.nodeType !== 1 || !root.isConnected) return;
        inspectIcon(root);
        if (loading) return;
        for (const el of root.querySelectorAll(selector)) {
            inspectIcon(el);
            if (loading) return;
        }
    }

    if (!window.CSS || (!CSS.supports("mask-image", "none") && !CSS.supports("-webkit-mask-image", "none"))) {
        restore();
        return;
    }
    const glyphSignature = value => value.split(/\s+/).filter(token => token.startsWith("bi-")).join(" ");
    observer = new MutationObserver(records => {
        // Batch and deduplicate targets. Attribute changes inspect only the
        // element itself, never its descendants. Added subtrees are scanned
        // once even when several records refer to the same insertion.
        const changed = new Set(), added = new Set();
        for (const record of records) {
            if (record.type === "attributes") {
                const current = record.target.getAttribute("class") || "";
                if (!current.includes("bi-")) continue;
                const previous = record.oldValue || "";
                if (previous === current || glyphSignature(previous) === glyphSignature(current)) continue;
                changed.add(record.target);
            } else {
                for (const node of record.addedNodes) {
                    if (node.nodeType === 1 && node.isConnected) added.add(node);
                }
            }
        }
        function insideAdded(node) {
            for (let parent = node.parentElement; parent; parent = parent.parentElement) {
                if (added.has(parent)) return true;
            }
            return false;
        }
        for (const root of added) {
            if (!insideAdded(root)) inspectTree(root);
            if (loading) return;
        }
        for (const el of changed) {
            if (!added.has(el) && !insideAdded(el)) inspectIcon(el);
            if (loading) return;
        }
    });
    observer.observe(document.body, {subtree:true, childList:true, attributes:true, attributeOldValue:true, attributeFilter:["class"]});
    inspectTree(document.body);
})();
