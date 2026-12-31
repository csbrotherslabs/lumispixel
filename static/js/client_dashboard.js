/* Match the saved cover editor framing without modifying the source image. */
(() => {
  'use strict';
  document.querySelectorAll('[data-studio-portrait]').forEach((image) => {
    const showInitials = () => image.remove();
    image.addEventListener('error', showInitials, { once: true });
    if (image.complete && !image.naturalWidth) showInitials();
  });

  const clamp = (value, fallback, min, max) => {
    const number = Number(value);
    return Number.isFinite(number) ? Math.min(max, Math.max(min, number)) : fallback;
  };
  document.querySelectorAll('[data-client-gallery-image]').forEach(image => {
    const x = clamp(image.dataset.coverX, 50, 0, 100);
    const y = clamp(image.dataset.coverY, 50, 0, 100);
    const zoom = clamp(image.dataset.coverZoom, 100, 100, 300) / 100;
    const position = `${x}% ${y}%`;
    image.style.objectPosition = position;
    image.style.transformOrigin = position;
    image.style.transform = `scale(${zoom})`;
    const unavailable = () => {
      image.hidden = true;
      const placeholder = image.parentElement?.querySelector('.client-hub__gallery-placeholder');
      if (placeholder) placeholder.hidden = false;
    };
    image.addEventListener('error', unavailable);
    if (image.complete && !image.naturalWidth) unavailable();
  });
})();

(() => {
  const menus = document.querySelectorAll('details.gallery-options');
  if (!menus.length) return;
  function dismissOutside(event) {
    for (const menu of menus) {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    }
  }
  document.addEventListener('click', dismissOutside, true);
  document.addEventListener('focusin', dismissOutside);
  for (const menu of menus) {
    if (menu.closest('.oa-page')) {
      menu.addEventListener('click', event => {
        const link = event.target.closest('a[href^="#"]');
        if (!link) return;
        const target = document.getElementById(link.hash.slice(1));
        if (!target) return;
        menu.open = false;
        if (target.matches('details.oa-panel')) {
          target.open = true;
          target.querySelector('summary').focus({preventScroll: true});
        } else {
          target.focus({preventScroll: true});
        }
      });
    }
    menu.addEventListener('keydown', event => {
      if (event.key !== 'Escape' || !menu.open) return;
      event.preventDefault();
      event.stopPropagation();
      menu.open = false;
      menu.querySelector('summary').focus({preventScroll: true});
    });
  }
})();

document.querySelector('.library-search select')?.addEventListener('change', event => {
  event.currentTarget.form.requestSubmit();
});

/* Keep native required validation available when scripting is disabled. */
document.querySelectorAll('.oa-page .gd-withdraw form').forEach(form => {
  const consent = form.querySelector('input[name="confirm"][required]');
  const submit = form.querySelector('button[type="submit"]');
  if (!consent || !submit) return;
  const sync = () => {
    submit.disabled = !consent.checked || form.getAttribute('aria-busy') === 'true';
  };
  consent.addEventListener('change', sync);
  form.addEventListener('reset', () => queueMicrotask(sync));
  window.addEventListener('pageshow', sync);
  sync();
});
