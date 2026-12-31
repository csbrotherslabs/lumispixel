(() => {
  'use strict';
  const slot = document.querySelector('[data-gallery-account]');
  if (!slot) return;
  const fallback = slot.firstElementChild;
  let menu, controller;
  async function load() {
    controller?.abort();
    const signal = (controller = new AbortController()).signal;
    try {
      const response = await fetch(slot.dataset.galleryAccount, {
        signal, mode: 'same-origin', credentials: 'same-origin', redirect: 'error',
        cache: 'no-store', referrerPolicy: 'no-referrer'
      });
      if (signal.aborted) return;
      if (response.status === 204) return slot.replaceChildren();
      if (!response.ok || !response.headers.get('Content-Type')?.startsWith('text/html')) return;
      const fragment = document.createElement('template');
      fragment.innerHTML = await response.text();
      const profile = fragment.content.querySelector('details.lp-gallery-profile');
      if (signal.aborted || !profile) return;
      const avatar = profile.querySelector('[data-default-avatar]');
      const portrait = avatar.cloneNode(false);
      profile.querySelector('.lp-gallery-identity')?.prepend(portrait);
      for (const image of [avatar, portrait]) {
        image.addEventListener('error', () => { image.src = image.dataset.defaultAvatar; }, {once:true});
      }
      profile.addEventListener('toggle', () => {
        if (!profile.open) {
          profile.querySelectorAll('details').forEach(item => { item.open = false; });
          return;
        }
        profile.querySelectorAll('[data-lpp-nav-image]').forEach(image => {
          image.src = image.dataset.lppNavImage;
          delete image.dataset.lppNavImage;
        });
      });
      menu = profile;
      const focused = slot.contains(document.activeElement);
      slot.replaceChildren(menu);
      if (focused) menu.querySelector('summary').focus();
    } catch { /* The server-rendered account settings link remains usable. */ }
  }
  for (const name of ['click', 'focusin']) {
    document.addEventListener(name, event => {
      if (menu?.open && !menu.contains(event.target)) menu.open = false;
    });
  }
  document.addEventListener('keydown', event => {
    if (!menu?.open || event.key !== 'Escape') return;
    const target = menu.querySelector('details[open]') || menu;
    target.open = false;
    target.querySelector('summary').focus();
  });
  window.addEventListener('pagehide', () => {
    controller?.abort();
    menu = null;
    slot.replaceChildren(fallback);
  });
  window.addEventListener('pageshow', event => { if (event.persisted) load(); });
  load();
})();
