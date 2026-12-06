/* MP7.13.5.8 — desktop carousel work is gated by visibility and user intent. */
(() => {
    "use strict";
    const root = document.querySelector("[data-login-carousel]");
    if (!root) return;
    const desktop = matchMedia("(min-width: 768px)");
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let loading = false, instance = null;
    let inView = !("IntersectionObserver" in window);
    let hovered = false;
    function syncAutoplay() {
        if (!instance?.autoplay) return;
        const allowed = desktop.matches && inView && !document.hidden &&
            !motion.matches && !hovered && !root.contains(document.activeElement);
        if (allowed && !instance.autoplay.running) instance.autoplay.start();
        else if (!allowed && instance.autoplay.running) instance.autoplay.stop();
    }
    if ("IntersectionObserver" in window) {
        const observer = new IntersectionObserver(entries => {
            inView = entries[0].isIntersecting && entries[0].intersectionRatio > 0;
            syncAutoplay();
        });
        observer.observe(root);
    }
    function initialize() {
        if (!desktop.matches || instance || typeof window.Swiper !== "function") return;
        root.setAttribute("data-login-carousel-ready", "");
        try {
            instance = new window.Swiper(root, {
                loop:true, speed:motion.matches ? 0 : 900, slidesPerView:"auto",
                spaceBetween:24, centeredSlides:true, grabCursor:true, watchSlidesProgress:true,
                keyboard:{enabled:true, onlyInViewport:true},
                autoplay:{enabled:false, delay:6500, disableOnInteraction:false, pauseOnMouseEnter:false},
                navigation:{nextEl:root.querySelector(".swiper-button-next"), prevEl:root.querySelector(".swiper-button-prev")},
                pagination:{el:root.querySelector(".swiper-pagination"), clickable:true},
                breakpoints:{768:{spaceBetween:28},1200:{spaceBetween:68}}
            });
            hovered = matchMedia("(hover: hover)").matches && root.matches(":hover");
            syncAutoplay();
        } catch (error) {
            root.removeAttribute("data-login-carousel-ready");
            throw error;
        }
    }
    function update() {
        if (!desktop.matches) {
            hovered = false;
            instance?.keyboard?.disable();
            syncAutoplay();
            return;
        }
        if (instance) {
            instance.keyboard?.enable();
            instance.update();
            hovered = matchMedia("(hover: hover)").matches && root.matches(":hover");
            syncAutoplay();
            return;
        }
        if (typeof window.Swiper === "function") { initialize(); return; }
        if (loading) return;
        loading = true;
        const script = document.createElement("script");
        script.src = root.dataset.swiperSrc;
        script.onload = () => { loading = false; initialize(); };
        script.onerror = () => { loading = false; script.remove(); };
        document.head.append(script);
    }
    root.addEventListener("pointerenter", event => {
        if (event.pointerType === "mouse") { hovered = true; syncAutoplay(); }
    });
    root.addEventListener("pointerleave", event => {
        if (event.pointerType === "mouse") { hovered = false; syncAutoplay(); }
    });
    root.addEventListener("focusin", syncAutoplay);
    root.addEventListener("focusout", () => queueMicrotask(syncAutoplay));
    document.addEventListener("visibilitychange", syncAutoplay);
    desktop.addEventListener("change", update);
    motion.addEventListener("change", () => {
        if (instance) instance.params.speed = motion.matches ? 0 : 900;
        syncAutoplay();
    });
    update();
})();
