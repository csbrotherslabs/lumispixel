/* One prepared JPEG per viewer selection. Never send a URL or infer delivery. */
(() => {
  'use strict';
  const viewer = document.querySelector('.lp-viewer');
  if (!viewer) return;
  let endpoint = '', pending, file, sharing = false, generation = 0;
  let phase = 'unavailable';
  let handoff;
  // A resolved Web Share call is a browser signal, not proof of delivery.
  viewer.addEventListener('lp:handoff', async event => {
    const {url, operation, receipt, ids} = event.detail;
    if (!receipt || !ids.length) return;
    const target = new URL(url, location.origin);
    if (target.origin !== location.origin || !target.pathname.endsWith('/share-photo/')) return;
    const csrf = viewer.querySelector('[name=csrfmiddlewaretoken]')?.value;
    if (!csrf) return;
    const device = innerWidth < 600 ? 'mobile' : innerWidth < 1024 ? 'tablet' : 'desktop';
    const body = new URLSearchParams({action:'report_share', receipt, device});
    ids.forEach(id => body.append('photo_ids', id));
    try {
      const response = await fetch(target, {
        method:'POST', credentials:'same-origin', cache:'no-store', redirect:'error',
        referrerPolicy:'origin', keepalive:true, body,
        headers:{'X-CSRFToken':csrf, 'X-Photo-Export':operation}
      });
      if (!response.ok) return;
      const {counts} = await response.json();
      viewer.dispatchEvent(new CustomEvent('lp:share-counts', {detail:counts}));
    } catch { /* Never repeat a share or export to recover analytics. */ }
  });
  function state(next, message = '') {
    phase = next;
    viewer.dataset.photoShareState = next;
    viewer.dispatchEvent(new CustomEvent('lp:photo-share-state', {detail: {phase, message}}));
  }
  function select(value) {
    generation++;
    pending?.abort();
    pending = file = handoff = null;
    endpoint = '';
    if (value) {
      const url = new URL(value, location.origin);
      if (url.origin === location.origin && !url.username && !url.password &&
          !url.search && !url.hash && url.pathname.endsWith('/share-photo/')) endpoint = url.href;
    }
    state(endpoint ? 'idle' : 'unavailable');
  }
  function canSend() {
    try {
      return window.isSecureContext && typeof File === 'function' && file instanceof File &&
        typeof navigator.share === 'function' &&
        typeof navigator.canShare === 'function' && navigator.canShare({files: [file]});
    } catch {
      return false;
    }
  }
  function identifier() {
    if (crypto.randomUUID) return crypto.randomUUID();
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    bytes[6] = (bytes[6] & 15) | 64;
    bytes[8] = (bytes[8] & 63) | 128;
    return Array.from(bytes, (n, i) => ([4, 6, 8, 10].includes(i) ? '-' : '') +
      n.toString(16).padStart(2, '0')).join('');
  }
  async function prepare(direct) {
    if (!endpoint || pending || file || sharing || phase !== 'idle') return;
    const csrf = viewer.querySelector('[name=csrfmiddlewaretoken]')?.value;
    if (!csrf) return state('blocked', 'Refresh the gallery to continue.');
    const scope = generation;
    const controller = pending = new AbortController();
    const sheet = viewer.querySelector('[data-photo-panel]');
    const cancelHandoff = () => { direct = false; };
    sheet?.addEventListener('close', cancelHandoff);
    state('preparing', 'Creating sharing copy…');
    try {
      const operation = identifier();
      const response = await fetch(endpoint, {
        method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        referrerPolicy: 'origin', signal: controller.signal,
        headers: {'X-CSRFToken': csrf, 'X-Photo-Export': operation, Accept: 'image/jpeg'}
      });
      if (scope !== generation) return;
      if (!response.ok) {
        return state('blocked', response.status === 409 ? 'This export was already prepared.' :
          'Photo unavailable. Refresh the gallery to check access and downloads.');
      }
      if (response.headers.get('Content-Type')?.split(';')[0] !== 'image/jpeg') throw new Error();
      const blob = await response.blob();
      if (scope !== generation) return;
      if (!blob.size) throw new Error();
      try { file = new File([blob], 'photo.jpg', {type: 'image/jpeg'}); }
      catch { file = blob; }
      handoff = {url:endpoint, operation, ids:[viewer.dataset.selectedPhoto],
        receipt:response.headers.get('X-Photo-Receipt')};
      const remaining = response.headers.get('X-Downloads-Remaining');
      if (remaining !== null) viewer.dispatchEvent(new CustomEvent('lp:downloads-remaining', {detail: remaining}));
      // The first tap authorizes one export. Some browsers expire activation
      // during the POST. Keep the same JPEG for a follow-up tap in that case.
      const panel = viewer.querySelector('[data-photo-panel]');
      const active = direct && panel?.open && viewer.open && document.visibilityState === 'visible' &&
        navigator.userActivation?.isActive;
      if (canSend()) {
        state('ready', 'Photo ready to share.');
        if (active) await send(true);
      } else {
        state('save', 'Save the photo to share it from your device.');
        if (active && !navigator.share) save();
      }
    } catch (error) {
      if (scope === generation && error.name !== 'AbortError') {
        state('blocked', 'Could not confirm the export. Refresh before trying again.');
      }
    } finally {
      sheet?.removeEventListener('close', cancelHandoff);
      if (scope === generation) pending = null;
    }
  }
  async function send(automatic = false) {
    if (!file || sharing || phase !== 'ready') return;
    if (!canSend()) return state('save', 'Save the photo to share it from your device.');
    const scope = generation;
    sharing = true;
    try {
      const report = handoff;
      const result = navigator.share({files: [file]});
      state('sharing');
      await result;
      if (report) viewer.dispatchEvent(new CustomEvent('lp:handoff', {detail:report}));
      if (scope === generation) state('ready');
    } catch (error) {
      if (scope !== generation) return;
      if (error.name === 'AbortError') state('ready', 'Sharing canceled.');
      else if (automatic && error.name === 'NotAllowedError') state('ready', 'Tap Share photo to continue.');
      else state('save', 'Sharing unavailable. You can save this photo instead.');
    } finally {
      sharing = false;
    }
  }
  function save() {
    if (!file || sharing || !['ready', 'save'].includes(phase)) return;
    const link = document.createElement('a');
    const url = URL.createObjectURL(file);
    link.href = url;
    link.download = 'photo.jpg';
    viewer.append(link);
    try { link.click(); } finally {
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    }
  }
  viewer.addEventListener('lp:photo-selection', event => select(event.detail));
  viewer.addEventListener('close', () => select(''));
  window.addEventListener('pagehide', () => select(''));
  viewer.addEventListener('click', event => {
    const control = event.target.closest('[data-photo-share-action]');
    if (!control || !viewer.open || !event.isTrusted) return;
    event.preventDefault();
    switch (control.dataset.photoShareAction) {
      case 'prepare': prepare(control.hasAttribute('data-direct-share')); break;
      case 'send': send(); break;
      case 'save': save(); break;
    }
  });
})();
