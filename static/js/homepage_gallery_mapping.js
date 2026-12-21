(() => {
    'use strict';

    if (!document.body.classList.contains('page-home')) {
        return;
    }

    const staticPath = (filename) => `/static/img/landing/gallery/${filename}`;

    const setImageSource = (selector, filename) => {
        const image = document.querySelector(selector);
        if (image) {
            image.src = staticPath(filename);
        }
    };

    // HP3–HP6 use Django static URLs directly; retain only legacy pricing mapping.
    setImageSource('.lumis-pricing-visual__primary img', 'executive-portrait.webp');
    setImageSource('.lumis-pricing-visual__secondary img', 'creative-rainbow-portrait.webp');
    // CTA portraits use Django static URLs for cache-safe desktop/mobile delivery.
})();
