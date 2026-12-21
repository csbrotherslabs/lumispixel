/* Reporting-only plot: no aggregation, requests, tracking, or external dependencies. */
(() => {
    "use strict";
    const canvas = document.querySelector("[data-reporting-chart]");
    const source = document.getElementById("reporting-plot");
    if (!canvas || !source || !canvas.getContext) return;
    let plot;
    try { plot = JSON.parse(source.textContent); } catch (_) { return; }
    if (!plot || !plot.points.length) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    function draw() {
        const {width, height} = canvas.getBoundingClientRect();
        if (width <= 0 || height <= 0) return;
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const css = getComputedStyle(canvas);
        const token = name => css.getPropertyValue(name).trim();
        ctx.font = `12px ${token("--lp-font-sans") || "sans-serif"}`;
        // Fit exact axis labels within a bounded plot. The table preserves exact
        // values even when a very long axis label needs a smaller font.
        const maxLabel = Math.max(...plot.ticks.map(t => ctx.measureText(t.label).width));
        const left = Math.min(maxLabel + 14, width * 0.40);
        const right = width - 8, top = 12, bottom = height - 34;
        const y = value => bottom - value * (bottom - top);
        ctx.textBaseline = "middle";
        ctx.textAlign = "right";
        ctx.fillStyle = token("--lp-text-secondary");
        for (const tick of plot.ticks) {
            const pos = y(tick.position);
            ctx.strokeStyle = token("--lp-color-border");
            ctx.lineWidth = 1;
            ctx.beginPath(); ctx.moveTo(left, pos); ctx.lineTo(right, pos); ctx.stroke();
            ctx.fillText(tick.label, left - 8, pos, Math.max(1, left - 8));
        }
        const zero = y(plot.zero);
        ctx.strokeStyle = token("--lp-color-border-strong");
        ctx.beginPath(); ctx.moveTo(left, zero); ctx.lineTo(right, zero); ctx.stroke();
        const pitch = (right - left) / plot.points.length;
        const bar = Math.max(1, Math.min(24, pitch * 0.66));
        plot.points.forEach((value, i) => {
            const x = left + (i + 0.5) * pitch;
            if (value === null) {
                ctx.strokeStyle = token("--lp-text-muted");
                ctx.beginPath(); ctx.moveTo(x - bar / 3, zero); ctx.lineTo(x + bar / 3, zero); ctx.stroke();
                return;
            }
            // Exact zero is a filled circle, missing is a stroke. A signed
            // observation extends below zero rather than getting clipped.
            ctx.fillStyle = token("--lp-color-brand");
            const pos = y(value);
            if (plot.zeros[i]) {
                ctx.beginPath(); ctx.arc(x, zero, Math.min(2.5, bar / 2), 0, 2 * Math.PI); ctx.fill();
            } else {
                ctx.fillRect(x - bar / 2, Math.min(pos, zero), bar, Math.abs(pos - zero));
            }
        });
        ctx.fillStyle = token("--lp-text-secondary");
        ctx.textBaseline = "bottom";
        ctx.textAlign = "left";
        ctx.fillText(plot.start, left, height - 3, (right-left)*0.48);
        if (plot.end !== plot.start) {
            ctx.textAlign = "right";
            ctx.fillText(plot.end, right, height - 3, (right-left)*0.48);
        }
        canvas.dataset.rendered = "true";
        canvas.dataset.theme = document.body.getAttribute("data-workspace-theme") || "light";
    }
    let frame;
    const schedule = () => {
        cancelAnimationFrame(frame);
        frame = requestAnimationFrame(draw);
    };
    if (typeof ResizeObserver !== "undefined") new ResizeObserver(schedule).observe(canvas);
    else window.addEventListener("resize", schedule);
    new MutationObserver(schedule).observe(document.body, {attributes: true, attributeFilter: ["data-workspace-theme"]});
    schedule();
})();
