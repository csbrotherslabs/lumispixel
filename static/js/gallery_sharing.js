/* Gallery links and file exports use separate permissions and user gestures. */
(() => {
  'use strict';
  const gallery = document.querySelector('[data-gallery-panel]');
  const viewer = document.querySelector('.lp-viewer');
  const panel = viewer?.querySelector('[data-photo-panel]');
  function wire(dialog) {
    dialog.addEventListener('click', event => {
      if (event.target === dialog || event.target.closest('[data-dismiss]')) dialog.close();
    });
    dialog.addEventListener('close', () => {
      const result = dialog.querySelector('.lp-share-result');
      if (result) result.textContent = '';
    });
  }
  async function copy(dialog, value) {
    const result = dialog.querySelector('.lp-share-result');
    try {
      await navigator.clipboard.writeText(value);
      result.textContent = 'Link copied';
      return true;
    } catch {
      const input = dialog.querySelector('input[readonly]');
      input.value = value;
      input.hidden = false;
      dialog.classList.add('lp-manual');
      input.focus();
      input.select();
      result.textContent = 'Select and copy the link above.';
      return false;
    }
  }
  function accent(dialog) {
    const hex = dialog.dataset.accent;
    if (!/^#[a-f0-9]{6}$/i.test(hex)) return;
    const [r,g,b] = hex.slice(1).match(/../g).map(channel => {
      const c = parseInt(channel, 16) / 255;
      return c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4;
    });
    dialog.style.setProperty('--share-accent', hex);
    dialog.style.setProperty('--share-ink', .2126*r + .7152*g + .0722*b > .179 ? '#000' : '#fff');
  }
  if (gallery) {
    wire(gallery);
    accent(gallery);
    const field = gallery.querySelector('input[readonly]');
    const url = field.value;
    const send = gallery.querySelector('[data-send-gallery]');
    const toggle = gallery.querySelector('[data-toggle-qr]');
    const qr = gallery.querySelector('#lp-share-qr');
    const cover = gallery.querySelector('[data-card-image]');
    const meta = key => document.querySelector('meta[property="og:' + key + '"]')?.content;
    gallery.querySelector('[data-card-title]').textContent = meta('title') || 'LumisPixel Gallery';
    cover.addEventListener('error', () => { cover.hidden = true; });
    function showQR(show) {
      toggle.setAttribute('aria-expanded', String(show));
      const label = toggle.querySelector('[data-qr-label]');
      if (label) label.textContent = show ? 'Hide QR code' : 'QR code';
      qr.hidden = !show;
      if (show) qr.scrollIntoView({block:'nearest'});
    }
    function record() {
      const form = gallery.querySelector('[data-share-event]');
      if (form) fetch(form.action, {method:'POST', body:new FormData(form), credentials:'same-origin',
        mode:'same-origin', redirect:'manual', referrerPolicy:'origin'}).catch(() => {});
    }
    try {
      send.hidden = !window.isSecureContext || !navigator.share ||
        (typeof navigator.canShare === 'function' && !navigator.canShare({url}));
    } catch { send.hidden = true; }
    field.addEventListener('click', () => field.select());
    toggle.addEventListener('click', () => showQR(qr.hidden));
    gallery.querySelector('[data-copy-gallery]').addEventListener('click', async () => {
      if (await copy(gallery, url)) record();
    });
    send.addEventListener('click', async () => {
      try {
        await navigator.share({url});
        record();
      } catch (error) {
        if (error.name === 'AbortError') return;
        if (!gallery.open) {
          send.hidden = true;
          gallery.showModal();
          showQR(false);
        }
        gallery.querySelector('.lp-share-result').textContent =
          'Sharing unavailable. Copy the link instead.';
      }
    });
    document.querySelectorAll('[data-nav-share],[data-glass-share],[data-client-qr-open],[data-qr-open]')
      .forEach(button => {
        button.setAttribute('aria-haspopup','dialog');
        button.addEventListener('click', () => {
          if (button.hasAttribute('data-glass-share') && matchMedia('(max-width: 767px)').matches && !send.hidden) {
            send.click();
            return;
          }
          const openQR = button.matches('[data-client-qr-open],[data-qr-open]');
          gallery.classList.remove('lp-manual');
          if (!cover.hasAttribute('src') && meta('image')) {
            cover.hidden = false;
            cover.src = meta('image');
          }
          gallery.showModal();
          gallery.scrollTop = 0;
          showQR(openQR);
        });
      });
  }
  if (!panel) return;
  wire(panel);
  const launch = viewer.querySelector('[data-viewer-share]');
  const heading = panel.querySelector('h2 span');
  const info = panel.querySelector('[data-photo-info]');
  const status = panel.querySelector('[data-export-status]');
  const prepare = panel.querySelector('[data-photo-share-action="prepare"]');
  const send = panel.querySelector('[data-photo-share-action="send"]');
  const save = panel.querySelector('[data-photo-share-action="save"]');
  const link = panel.querySelector('[data-copy-photo]');
  const left = panel.querySelector('[data-left-label]');
  const quota = panel.querySelector('.lp-share-quota');
  let notice = '';
  function update() {
    if (!prepare) return;
    const phase = viewer.dataset.photoShareState || 'unavailable';
    const ready = phase === 'ready' || phase === 'sharing';
    const fallback = phase === 'save';
    const exhausted = left && panel.dataset.left === '0';
    const limited = exhausted && !ready && !fallback;
    const focused = panel.querySelector(':focus');
    panel.querySelector('[data-ready-icon]').hidden = !ready;
    panel.classList.toggle('lp-prepared', ready || fallback);
    heading.textContent = fallback ? 'Save photo' : ready ? 'Photo ready' : 'Share photo';
    prepare.hidden = limited || !['idle','preparing'].includes(phase);
    prepare.disabled = phase === 'preparing';
    prepare.textContent = prepare.disabled ? 'Creating copy…' :
      (navigator.share && navigator.canShare ? 'Share photo' : 'Save photo');
    info.hidden = fallback || limited || ['blocked', 'unavailable'].includes(phase);
    send.hidden = !ready;
    send.disabled = phase === 'sharing';
    save.hidden = !ready && !fallback;
    save.disabled = send.disabled;
    save.classList.toggle('lp-primary', fallback);
    panel.querySelector('[data-save-close]').hidden = !fallback;
    if (left) {
      quota.hidden = ['blocked', 'unavailable'].includes(phase);
      const n = Number(panel.dataset.left);
      left.textContent = n + (n === 1 ? ' download left' : ' downloads left');
      panel.querySelector('[data-cost]').textContent = ready || fallback ? 'No extra download to share or save.' :
        limited ? 'The download limit has been reached.' : 'Sharing or saving uses 1 download.';
    }
    status.textContent = fallback ? 'File sharing is unavailable. Save the photo, then share it from your photos app.' :
      phase === 'unavailable' ? (link ? 'Only photo links are available here.' : 'Photo unavailable.') :
      phase === 'blocked' || phase === 'ready' ? notice : '';
    if (panel.open && (focused?.hidden || (focused === prepare && prepare.disabled))) {
      (fallback ? save : ready ? send : panel.querySelector('[data-dismiss]')).focus();
    }
  }
  viewer.addEventListener('lp:photo-share-state', event => {
    notice = event.detail.message;
    update();
  });
  viewer.addEventListener('lp:downloads-remaining', event => {
    if (left) panel.dataset.left = event.detail;
    update();
  });
  const thumbnail = panel.querySelector('[data-selected-thumbnail]');
  panel.addEventListener('close', () => {
    thumbnail?.removeAttribute('src');
    panel.classList.remove('lp-manual');
  });
  launch.addEventListener('click', () => {
    if (thumbnail) {
      const card = document.getElementById('photo-' + viewer.dataset.selectedPhoto);
      const image = card?.querySelector('[data-gallery-thumbnail], a img');
      const src = image?.currentSrc || image?.getAttribute('src');
      thumbnail.hidden = !src;
      thumbnail.onerror = () => { thumbnail.hidden = true; };
      if (src) thumbnail.src = src;
    }
    if (link) {
      panel.querySelector('input[readonly]').hidden = true;
      link.hidden = !/^\d+$/.test(viewer.dataset.selectedPhoto);
    }
    update();
    panel.showModal();
  });
  new ResizeObserver(() => { if (panel.open) viewer.style.setProperty("--sheet-height", panel.offsetHeight + "px"); }).observe(panel);
  panel.addEventListener('keydown', event => event.stopPropagation());
  panel.addEventListener('cancel', event => event.stopPropagation());
  viewer.addEventListener('close', () => { if (panel.open) panel.close(); });
  link?.addEventListener('click', () => {
    const base = viewer.dataset.shareUrl;
    const id = viewer.dataset.selectedPhoto;
    if (!base || !/^\d+$/.test(id)) return;
    const target = new URL(base, location.origin);
    if (!/^\/galleries\/g\/[a-f0-9-]{36}\/$/i.test(target.pathname) || target.username || target.password ||
        (target.origin !== location.origin && target.href !== document.querySelector('link[rel="canonical"]')?.href)) return;
    target.search = '?photo=' + id;
    target.hash = '';
    copy(panel, target.href);
  });
})();
