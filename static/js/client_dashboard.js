/* Match the saved cover editor framing without modifying the source image. */
(() => {
  'use strict';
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
  if (typeof window.HTMLDialogElement?.prototype.showModal !== 'function') return;
  document.querySelectorAll('details.gallery-options').forEach(menu => {
    const dialog = menu.parentElement.querySelector('.gallery-modal');
    if (!dialog) return;
    const trigger = menu.querySelector('summary');
    // Honor clicks made while the deferred script was downloading.
    const alreadyOpen = menu.open;
    menu.open = false;
    trigger.setAttribute('aria-haspopup', 'dialog');
    dialog.append(menu.querySelector('.gallery-options__list'));
    trigger.addEventListener('click', event => {
      event.preventDefault();
      dialog.showModal();
    });
    dialog.querySelector('button').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', event => {
      if (event.target !== dialog) return;
      const rect = dialog.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right ||
          event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
    });
    if (alreadyOpen) dialog.showModal();
    dialog.addEventListener('close', () => trigger.focus({preventScroll: true}));
  });
})();
