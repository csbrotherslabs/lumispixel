/* Selection lives only on the current gallery page. No token or photo persistence. */
(() => {
  'use strict';
  const viewer = document.querySelector('.lp-viewer');
  const csrf = viewer?.querySelector('[name=csrfmiddlewaretoken]')?.value;
  const cards = [...document.querySelectorAll('[data-client-photo]')].filter(card =>
    /^photo-\d+$/.test(card.id) && card.querySelector('[data-photo-export]'));
  if (!csrf || !cards.length) return;

  const start = document.createElement('button');
  start.className = 'lp-pick-start';
  start.type = 'button';
  start.textContent = 'Select photos';
  cards[0].parentElement.before(start);
  const bar = document.createElement('section');
  bar.className = 'lp-pick-bar';
  bar.setAttribute('aria-label', 'Selected photos');
  bar.hidden = true;
  bar.innerHTML = `
    <div class="lp-pick-summary"><strong></strong><button type="button" data-end>Cancel</button></div>
    <div class="lp-pick-actions">
      <button type="button" data-send>Share</button>
      <button type="button" data-save>Download</button>
      <button type="button" data-star>Favorite</button>
    </div>
    <div role="status"></div>`;
  document.body.append(bar);
  const get = selector => bar.querySelector(selector);
  const send = get('[data-send]'), save = get('[data-save]'), star = get('[data-star]');
  const end = get('[data-end]'), status = get('[role=status]');
  const chosen = new Set();
  const pickers = new Map();
  let busy = false, prepared = null, blocked = false;
  const favoriteForm = card => card.querySelector('[data-favorite-form]');
  const defaults = 'Up to 10 photos · Each prepared JPEG counts as one client download.';
  function update(message) {
    get('strong').textContent = chosen.size + ' of 10 selected';
    status.textContent = message;
    send.textContent = prepared ? 'Share now' : 'Share (' + chosen.size + ')';
    send.hidden = !!prepared && !prepared.native;
    save.textContent = prepared ? 'Save ZIP' : 'Download';
    star.hidden = !!prepared || !cards.some(favoriteForm);
    send.disabled = save.disabled = busy || blocked || !chosen.size;
    star.disabled = busy || !chosen.size || ![...chosen].every(favoriteForm);
    end.disabled = busy;
    end.textContent = prepared || blocked ? 'Done' : 'Cancel';
    for (const [card, picker] of pickers) {
      picker.disabled = busy || !!prepared || blocked;
      picker.setAttribute('aria-pressed', String(chosen.has(card)));
    }
  }
  function close() {
    if (busy) return;
    for (const [card, picker] of pickers) {
      picker.remove();
      for (const element of card.querySelectorAll('[data-pick-inert]')) {
        element.inert = false;
        element.removeAttribute('data-pick-inert');
      }
    }
    pickers.clear();
    chosen.clear();
    prepared = null;
    blocked = false;
    bar.hidden = true;
    document.body.classList.remove('lp-picking');
    start.hidden = false;
    start.focus({preventScroll:true});
  }
  start.onclick = () => {
    start.hidden = true;
    bar.hidden = false;
    document.body.classList.add('lp-picking');
    cards.forEach((card, i) => {
      const picker = document.createElement('button');
      picker.className = 'lp-pick-photo';
      picker.type = 'button';
      picker.setAttribute('aria-label', 'Select photo ' + (i + 1));
      picker.onclick = () => {
        if (chosen.has(card)) chosen.delete(card);
        else if (chosen.size < 10) chosen.add(card);
        else return update('Ten photos selected. Deselect one to add another.');
        update(defaults);
      };
      pickers.set(card, picker);
      for (const element of card.children) {
        if (!element.inert) {
          element.inert = true;
          element.setAttribute('data-pick-inert', '');
        }
      }
      card.append(picker);
    });
    update(defaults);
    [...pickers.values()].find(p => p.getClientRects().length)?.focus({preventScroll:true});
  };
  end.onclick = close;
  document.addEventListener('keydown', e => {
    if (!bar.hidden && e.key === 'Escape' && !document.querySelector('dialog[open]')) close();
  });
  document.querySelector('[data-close-gallery]')?.addEventListener('click', close);
  window.addEventListener('pageshow', e => { if (e.persisted && !bar.hidden) close(); });

  function local(value) {
    const url = new URL(value, location.href);
    if (url.origin !== location.origin || url.username || url.password || url.search || url.hash) throw Error();
    return url;
  }
  const post = (url, body, headers) => fetch(url, {
    method:'POST', credentials:'same-origin', cache:'no-store', redirect:'error',
    referrerPolicy:'origin', body, headers:{'X-CSRFToken':csrf, ...headers}
  });
  star.onclick = async () => {
    busy = true;
    update('Adding favorites…');
    let saved = 0;
    try {
      for (const card of chosen) {
        const form = favoriteForm(card);
        const body = new FormData(form);
        body.set('favorite_action', 'add');
        const result = await post(local(form.action), body, {'X-Requested-With':'XMLHttpRequest'});
        if (!result.ok) throw Error();
        const data = await result.json();
        if (!data.favorited) throw Error();
        saved++;
        card.dataset.favorite = 'true';
        card.classList.add('is-favorite');
        const button = form.querySelector('button');
        button.setAttribute('aria-pressed', 'true');
        button.setAttribute('aria-label', 'Remove favorite');
        if (button.hasAttribute('title')) button.title = 'Remove favorite';
        const label = button.querySelector('.lp-photo-action__label');
        if (label) label.textContent = 'Remove Favorite';
        button.querySelector('[data-favorite-icon]')?.classList.add('is-filled');
        const count = form.querySelector('[data-favorite-count]');
        if (count) {
          count.textContent = data.favorite_count;
          count.classList.remove('is-empty');
        }
        document.dispatchEvent(new CustomEvent('lumispixel:favorite-changed',
          {detail:{photo:card, favorited:true}}));
      }
    } catch {
      // Keep confirmed successes. The add-only operation is safe to retry.
    } finally {
      busy = false;
      update(saved === chosen.size ? 'All selected photos are in Favorites.' :
        saved + ' of ' + chosen.size + ' confirmed. Check access and try again.');
    }
  };

  function operationId() {
    if (crypto.randomUUID) return crypto.randomUUID();
    return Array.from(crypto.getRandomValues(new Uint8Array(16)),
      n => n.toString(16).padStart(2,'0')).join('');
  }
  async function prepare(download) {
    if (busy || prepared || blocked || !chosen.size) return;
    busy = true;
    update('Preparing protected JPEGs…');
    try {
      const first = [...chosen][0];
      const url = local(first.querySelector('[data-photo-export]').dataset.photoExport);
      if (!url.pathname.endsWith('/share-photo/')) throw Error();
      const body = new URLSearchParams();
      for (const card of chosen) body.append('photo_ids', card.id.slice(6));
      const response = await post(url, body, {'X-Photo-Export':operationId(), Accept:'application/zip'});
      if (!response.ok || response.headers.get('Content-Type') !== 'application/zip') throw Error();
      const zip = await response.blob();
      if (!zip.size) throw Error();
      const remaining = response.headers.get('X-Downloads-Remaining');
      if (remaining !== null) viewer.dispatchEvent(new CustomEvent('lp:downloads-remaining',{detail:remaining}));
      prepared = {zip, native:false};
      viewer.dispatchEvent(new CustomEvent('lp:batch-exported', {detail:[...chosen]}));
      try {
        const files = response.headers.get('X-Photo-Spans').split(',').map((span, i) => {
          const [start, size] = span.split(':').map(Number);
          if (!(start >= 0 && size > 0 && start + size <= zip.size)) throw Error();
          return new File([zip.slice(start, start + size)], 'photo-' + (i+1) + '.jpg', {type:'image/jpeg'});
        });
        if (files.length === chosen.size && window.isSecureContext && navigator.share && navigator.canShare({files})) {
          prepared = {zip, files, native:true};
        }
      } catch { /* The ZIP remains available on browsers without file sharing. */ }
      busy = false;
      if (download) return saveZip();
      update(prepared.native ? 'Photos ready. Tap Share now to choose an app.' :
        'File sharing unavailable. Save the ZIP and extract the photos to share.');
      (prepared.native ? send : save).focus();
    } catch {
      busy = false;
      blocked = true;
      update('Could not confirm the export. Check gallery access and remaining downloads before retrying.');
    }
  }
  function saveZip() {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(prepared.zip);
    link.download = 'photos.zip';
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    update('Download requested. Save ZIP again if needed without using more downloads.');
  }
  save.onclick = () => prepared ? saveZip() : prepare(true);
  send.onclick = async () => {
    if (!prepared) return prepare(false);
    if (!prepared.native || busy) return;
    busy = true;
    update('Opening share menu…');
    let message = 'Photos ready. Reuse these copies or tap Done.';
    try {
      await navigator.share({files:prepared.files});
    } catch (error) {
      message = error.name === 'AbortError' ? 'Sharing canceled. Your photos are still ready.' :
        'This app could not share the files. Try again or save the ZIP.';
    } finally {
      busy = false;
      update(message);
    }
  };
})();
