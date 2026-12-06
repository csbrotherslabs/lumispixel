/* Opt-in local DEBUG diagnostics: no storage, upload or visitor IDs.
 * Diagnostic snapshots, not certified field Core Web Vitals. */
(() => {
    "use strict";
    if (!("performance" in window)) return;
    let lcp = null, cls = null, eventMax = null, longTasks = null;
    let firstHidden = document.hidden ? 0 : Infinity;
    let sessionStart = null, lastShift = null, sessionValue = 0;
    document.addEventListener("visibilitychange", () => {
        if (document.hidden) firstHidden = Math.min(firstHidden, performance.now());
    });
    const supported = window.PerformanceObserver?.supportedEntryTypes || [];
    const observe = (type, callback, options = {}) => {
        if (!supported.includes(type)) return false;
        try {
            new PerformanceObserver(list => {
                for (const entry of list.getEntries()) {
                    if (entry.startTime < firstHidden) callback(entry);
                }
            }).observe({type, buffered: true, ...options});
            return true;
        } catch (_) { return false; }
    };
    observe("largest-contentful-paint", entry => { lcp = entry.startTime; });
    if (observe("layout-shift", entry => {
        if (entry.hadRecentInput) return;
        if (lastShift === null || entry.startTime - lastShift >= 1000 ||
                entry.startTime - sessionStart >= 5000) {
            sessionStart = entry.startTime;
            sessionValue = 0;
        }
        lastShift = entry.startTime;
        sessionValue += entry.value;
        cls = Math.max(cls, sessionValue);
    })) cls = 0;
    observe("event", entry => {
        if (entry.interactionId) eventMax = Math.max(eventMax || 0, entry.duration);
    }, {durationThreshold: 16});
    if (observe("longtask", () => { longTasks += 1; })) longTasks = 0;
    const round = value => value === null ? null : Math.round(value * 1000) / 1000;
    Object.defineProperty(window, "lumisPerformance", {value: Object.freeze({
        snapshot() {
            const nav = performance.getEntriesByType("navigation")[0];
            const resources = performance.getEntriesByType("resource");
            const groups = {};
            for (const entry of resources) {
                const type = ["script", "link", "img", "css", "fetch", "xmlhttprequest"].includes(entry.initiatorType)
                    ? entry.initiatorType : "other";
                const group = groups[type] ||= {count: 0, transferBytes: 0};
                group.count += 1;
                group.transferBytes += entry.transferSize || 0;
            }
            return {
                navigationTtfbMs: nav ? round(nav.responseStart - nav.startTime) : null,
                appMs: nav?.serverTiming?.find(entry => entry.name === "app")?.duration ?? null,
                lcpSnapshotMs: round(lcp), clsSnapshot: round(cls),
                maxObservedInteractionEventMs: round(eventMax), longTaskCount: longTasks,
                resourceGroups: groups, resourceTimingMayBeIncomplete: true
            };
        }
    })});
})();
