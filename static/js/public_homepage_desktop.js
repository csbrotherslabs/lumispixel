/* MP7.13.5.9 — request desktop-only demo modules only at their breakpoint. */
(() => {
    "use strict";
    const loader = document.currentScript;
    if (!loader) return;
    const desktop = matchMedia("(min-width: 768px)");
    const modules = ["showcase", "intelligence", "workflow", "marketplace"];
    const requested = new Set();
    function load() {
        if (!desktop.matches) return;
        for (const name of modules) {
            const url = loader.dataset[name];
            if (!url || requested.has(name)) continue;
            requested.add(name);
            const script = document.createElement("script");
            script.src = url;
            script.async = true; // independent, progressively enhanced modules
            script.fetchPriority = "low";
            script.onerror = () => {
                requested.delete(name);
                script.remove();
                // Keep the server-rendered fallback. A later breakpoint change
                // can retry; no timer or request retry loop.
            };
            document.head.append(script);
        }
    }
    desktop.addEventListener("change", load);
    load();
})();
