/* MP7.13.5.3 — isolate the desktop login carousel from generic theme scripts. */
(() => {
    "use strict";
    const root = document.querySelector("[data-login-carousel]");
    if (!root) return;
    const desktop = matchMedia("(min-width: 768px)");
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let loading = false, instance = null;
    function initialize() {
        if (!desktop.matches || instance || typeof window.Swiper !== "function") return;
        root.setAttribute("data-login-carousel-ready", "");
        try {
            instance = new window.Swiper(root, {
                loop:true, speed:motion.matches ? 0 : 900, slidesPerView:"auto",
                spaceBetween:24, centeredSlides:true, grabCursor:true, watchSlidesProgress:true,
                keyboard:{enabled:true, onlyInViewport:true},
                autoplay:motion.matches ? false : {delay:6500, disableOnInteraction:false, pauseOnMouseEnter:true},
                navigation:{nextEl:root.querySelector(".swiper-button-next"), prevEl:root.querySelector(".swiper-button-prev")},
                pagination:{el:root.querySelector(".swiper-pagination"), clickable:true},
                breakpoints:{768:{spaceBetween:28},1200:{spaceBetween:68}}
            });
            root.addEventListener("focusin", () => instance.autoplay?.stop());
            root.addEventListener("focusout", event => {
                if (desktop.matches && !motion.matches && !root.contains(event.relatedTarget)) instance.autoplay?.start();
            });
        } catch (error) {
            root.removeAttribute("data-login-carousel-ready");
            throw error;
        }
    }
    function update() {
        if (!desktop.matches) { instance?.autoplay?.stop(); return; }
        if (instance) {
            instance.update();
            if (!motion.matches && !root.contains(document.activeElement)) instance.autoplay?.start();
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
    desktop.addEventListener("change", update);
    motion.addEventListener("change", () => {
        if (!instance) return;
        instance.params.speed = motion.matches ? 0 : 900;
        if (motion.matches) instance.autoplay?.stop();
        else if (desktop.matches && !root.contains(document.activeElement)) instance.autoplay?.start();
    });
    update();
})();
