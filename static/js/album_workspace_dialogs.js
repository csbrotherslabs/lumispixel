(() => {
  'use strict';
  const details = document.querySelector('[data-al4-details-dialog]');
  const picker = document.querySelector('[data-al4-picker]');
  if (!details || !picker) return;
  const local = value => {
    const url = new URL(value, location.href);
    if (url.origin !== location.origin) throw Error('This action is unavailable.');
    return url;
  };
  const checkedResponse = async response => {
    if (!response.ok || response.redirected) throw Error('Unable to complete the request. Refresh or try again.');
    return response;
  };
  let detailController, detailVersion = 0, saving = false;
  const detailContent = details.querySelector('[data-al4-details-content]');
  function statusNode(message) {
    const node = document.createElement('p'); node.setAttribute('role', 'status'); node.textContent = message; return node;
  }
  async function openDetails() {
    if (details.open) return;
    details.showModal();
    detailContent.replaceChildren(statusNode('Loading album details…'));
    detailController?.abort();
    detailController = new AbortController();
    const current = ++detailVersion;
    try {
      const response = await checkedResponse(await fetch(local(details.dataset.url), {
        credentials:'same-origin', cache:'no-store', signal:detailController.signal,
        headers:{'X-Requested-With':'XMLHttpRequest'}
      }));
      const html = await response.text();
      if (current === detailVersion && details.open) detailContent.innerHTML = html;
    } catch (error) {
      if (error.name !== 'AbortError' && current === detailVersion) detailContent.replaceChildren(statusNode('Album details could not be loaded. Close and reopen to retry.'));
    }
  }
  document.querySelectorAll('[data-al4-open-details]').forEach(button => button.addEventListener('click', openDetails));
  details.addEventListener('submit', async event => {
    const form = event.target.closest('[data-al4-details-form]');
    if (!form) return;
    event.preventDefault();
    if (saving) return;
    saving = true;
    const button = form.querySelector('[type=submit]'), feedback = form.querySelector('[data-al4-save-feedback]');
    const data = new FormData(form);
    button.disabled = true; feedback.textContent = 'Saving…';
    form.querySelectorAll('[data-field-error]').forEach(node => {node.hidden = true; node.textContent = '';});
    form.querySelectorAll('[aria-invalid]').forEach(node => node.removeAttribute('aria-invalid'));
    try {
      const response = await fetch(local(form.action), {method:'POST', credentials:'same-origin', body:data,
        headers:{'X-Requested-With':'XMLHttpRequest'}});
      if (response.redirected) throw Error('Your session may have expired. Refresh and try again.');
      const payload = await response.json();
      if (response.status === 400 && payload.errors) {
        const messages = [];
        for (const [field, errors] of Object.entries(payload.errors)) {
          const message = errors.map(item => item.message).join(' ');
          const node = [...form.querySelectorAll('[data-field-error]')].find(item => item.dataset.fieldError === field);
          if (node) {node.textContent = message; node.hidden = false; form.elements.namedItem(field)?.setAttribute('aria-invalid','true');}
          else messages.push(message);
        }
        feedback.textContent = messages.join(' ') || 'Please correct the highlighted fields.';
        return;
      }
      if (!response.ok || !payload.ok) throw Error(payload.error || 'Unable to save album details.');
      location.reload();
    } catch (error) { feedback.textContent = error.message; }
    finally { saving = false; button.disabled = false; }
  });
  details.addEventListener('close', () => {detailController?.abort(); ++detailVersion; detailContent.replaceChildren();});
  const search = picker.querySelector('[data-al4-search]');
  const grid = picker.querySelector('[data-al4-picker-grid]');
  const feedback = picker.querySelector('[data-al4-picker-feedback]');
  const selectPage = picker.querySelector('[data-al4-select-page]');
  const previous = picker.querySelector('[data-al4-prev]'), next = picker.querySelector('[data-al4-next]');
  const form = picker.querySelector('[data-al4-add-form]'), submit = form.querySelector('[type=submit]');
  const selected = new Set(), limit = 900;
  let query = '', page = 1, pages = 1, visible = [], controller, version = 0, loading = false, adding = false;
  function sync() {
    const n = visible.filter(id => selected.has(id)).length;
    selectPage.checked = !!visible.length && n === visible.length;
    selectPage.indeterminate = n > 0 && n < visible.length;
    selectPage.disabled = loading || adding || !visible.length;
    previous.disabled = loading || adding || page <= 1;
    next.disabled = loading || adding || page >= pages;
    picker.querySelector('[data-al4-selected]').textContent = selected.size.toLocaleString() + ' selected';
    picker.querySelector('[data-al4-clear]').disabled = adding || !selected.size;
    search.querySelector('button').disabled = adding;
    submit.disabled = adding || loading || !selected.size;
    grid.querySelectorAll('input').forEach(input => {input.checked = selected.has(input.value); input.disabled = adding || loading;});
  }
  function renderPhotos(rows) {
    grid.replaceChildren();
    for (const photo of rows) {
      const card = document.createElement('label'); card.className = 'lp-al4-pick-card';
      const media = document.createElement('span'); media.className = 'lp-al4-pick-media';
      const image = document.createElement('img'); image.alt = ''; image.loading = 'lazy'; image.decoding = 'async';
      if (photo.thumbnail) image.src = photo.thumbnail;
      const placeholder = document.createElement('span'); placeholder.textContent = 'Photo unavailable'; placeholder.hidden = !!photo.thumbnail;
      image.addEventListener('error', () => {image.hidden = true; placeholder.hidden = false;});
      if (!photo.thumbnail) image.hidden = true;
      const check = document.createElement('input'); check.type = 'checkbox'; check.value = photo.id; check.setAttribute('aria-label','Select ' + photo.name);
      const name = document.createElement('span'); name.className = 'lp-al4-pick-name'; name.textContent = photo.name; name.title = photo.name;
      media.append(image, placeholder, check); card.append(media, name); grid.append(card);
    }
  }
  async function load(number) {
    controller?.abort(); controller = new AbortController(); const current = ++version;
    loading = true; visible = []; feedback.textContent = 'Loading photos…'; grid.replaceChildren(); sync();
    try {
      const url = local(picker.dataset.url); url.searchParams.set('q',query); url.searchParams.set('page',number);
      const response = await checkedResponse(await fetch(url, {credentials:'same-origin',cache:'no-store',signal:controller.signal}));
      const data = await response.json();
      if (current !== version || !picker.open) return;
      page = data.page; pages = data.pages; visible = data.photos.map(photo => photo.id);
      picker.querySelector('[data-al4-page]').textContent = 'Page ' + page + ' of ' + pages;
      picker.querySelector('[data-al4-results]').textContent = data.total.toLocaleString() + ' available';
      renderPhotos(data.photos);
      feedback.textContent = data.photos.length ? '' : query ? 'No available photos match this search.' : 'All eligible gallery photos are already in this album, or none are ready yet.';
    } catch (error) {
      if (current === version && error.name !== 'AbortError') feedback.textContent = 'Unable to load photos. Search again to retry.';
    } finally { if (current === version) {loading = false; sync();} }
  }
  document.querySelectorAll('[data-al4-open-picker]').forEach(button => button.addEventListener('click', () => {
    if (picker.open) return;
    selected.clear(); search.reset(); query = ''; page = pages = 1; picker.showModal(); load(1);
  }));
  search.addEventListener('submit',event => {event.preventDefault(); if (!adding) {query = search.elements.q.value.trim(); load(1);}});
  previous.addEventListener('click', () => load(page-1));
  next.addEventListener('click', () => load(page+1));
  grid.addEventListener('change',event => {
    const input = event.target.closest('input[type=checkbox]');
    if (!input) return;
    if (input.checked) {if (selected.size < limit) selected.add(input.value); else feedback.textContent = 'Choose up to 900 photos per batch.';}
    else selected.delete(input.value);
    sync();
  });
  selectPage.addEventListener('change', () => {
    if (selectPage.checked && selected.size + visible.filter(id => !selected.has(id)).length > limit) feedback.textContent = 'Choose up to 900 photos per batch.';
    else visible.forEach(id => selectPage.checked ? selected.add(id) : selected.delete(id));
    sync();
  });
  picker.querySelector('[data-al4-clear]').addEventListener('click', () => {selected.clear();sync();});
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (adding || loading || !selected.size) return;
    adding = true; sync(); feedback.textContent = 'Adding photos…';
    const data = new FormData(form); data.set('action','add'); selected.forEach(id => data.append('photo_ids',id));
    try {
      const response = await fetch(local(picker.dataset.actionUrl), {method:'POST',credentials:'same-origin',body:data,headers:{'X-Requested-With':'XMLHttpRequest'}});
      if (response.redirected) throw Error('Your session may have expired. Refresh and try again.');
      const result = await response.json();
      if (!response.ok || !result.ok) throw Error(result.error || 'Unable to add photos.');
      location.reload();
    } catch (error) {feedback.textContent = error.message;}
    finally {adding = false;sync();}
  });
  picker.addEventListener('close', () => {controller?.abort(); ++version; selected.clear(); grid.replaceChildren(); visible = [];});
  // Native dialog backdrop events target the dialog itself. Require both
  // pointer endpoints outside its box so dragging or selecting text never closes it.
  const outsideDetails = event => {
    const rect = details.getBoundingClientRect();
    return event.target === details && (event.clientX < rect.left || event.clientX >= rect.right ||
      event.clientY < rect.top || event.clientY >= rect.bottom);
  };
  let backdropPress = false;
  details.addEventListener('pointerdown', event => {backdropPress = event.isPrimary && event.button === 0 && outsideDetails(event);});
  details.addEventListener('pointercancel', () => {backdropPress = false;});
  details.addEventListener('close', () => {backdropPress = false;});
  details.addEventListener('click', event => {
    if (backdropPress && outsideDetails(event) && !saving) details.close();
    backdropPress = false;
  });
  for (const dialog of [details,picker]) {
    const busy = () => dialog === details ? saving : adding;
    dialog.addEventListener('cancel', event => {if (busy()) event.preventDefault();});
    dialog.addEventListener('click',event => {
      if (event.target.closest('[data-al4-close]') && !busy()) dialog.close();
    });
  }
})();
