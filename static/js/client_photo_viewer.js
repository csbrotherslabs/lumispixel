/* Shared viewer: move existing forms, rather than duplicating their state/listeners. */
(function () {
  'use strict';
  const viewer = document.querySelector('.lp-viewer');
  if (!viewer) return;
  const image = viewer.querySelector('[data-photo-lightbox-image]');
  const aside = viewer.querySelector('.lp-viewer__comments');
  const commentButton = viewer.querySelector('[data-viewer-comments]');
  const favoriteButton = viewer.querySelector('[data-viewer-favorite]');
  const download = viewer.querySelector('[data-viewer-download]');
  const original = viewer.querySelector('[data-viewer-original]');
  let current, panel, home, opener, previewVersion = 0;
  function restore() {
    if (panel && home) { panel.hidden = true; home.replaceWith(panel); }
    panel = home = null;
  }
  const compact = new Intl.NumberFormat('en', {notation:'compact', maximumFractionDigits:1});
  function displayShares(card, value) {
    const badge = card?.querySelector('[data-share-count]');
    if (!badge) return;
    const total = Math.max(Number(badge.dataset.total || 0), Number(value));
    badge.dataset.total = String(total);
    badge.textContent = total >= 1000 ? compact.format(total) : String(total);
    badge.closest('button').setAttribute('aria-label', 'Share photo, ' + total + (total === 1 ? ' share' : ' shares'));
    if (card === current) counts();
  }
  document.querySelectorAll('[data-share-count]').forEach(badge =>
    displayShares(badge.closest('[data-client-photo]'), badge.textContent));
  viewer.addEventListener('lp:share-counts', event => {
    for (const [id, value] of Object.entries(event.detail)) {
      if (Number.isSafeInteger(value)) displayShares(document.getElementById('photo-' + id), value);
    }
  });
  function counts() {
    const badge = viewer.querySelector('[data-viewer-share-count]');
    const source = current?.querySelector('[data-share-count]');
    if (badge) {
      badge.hidden = !source;
      badge.textContent = source?.textContent || '0';
    }
    viewer.querySelector('[data-viewer-comment-count]').textContent = current?.querySelector('[data-comment-count]')?.textContent || '0';
    viewer.querySelector('[data-viewer-favorite-count]').textContent = current?.querySelector('[data-favorite-count]')?.textContent || '0';
    viewer.querySelector('[data-viewer-thread-count]').textContent = viewer.querySelector('[data-viewer-comment-count]').textContent;
    favoriteButton.setAttribute('aria-pressed', String(current?.dataset.favorite === 'true'));
  }
  function renderCommentLike(button, liked, count) {
    button.setAttribute('aria-pressed', String(liked));
    button.setAttribute('aria-label', liked ? 'Unlike comment' : 'Like comment');
    button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 10v11H3V10h4Zm0 0 5-7c2 0 3 1 3 3l-1 4h5a2 2 0 0 1 2 2l-2 7a2 2 0 0 1-2 2H7"/></svg>';
    const label=document.createElement('span');
    label.textContent=String(count);
    button.append(label);
  }
  function decorateComments() {
    if (!panel) return;
    const composer = panel.querySelector('[data-comment-form]');
    if (composer && !composer.classList.contains('lp-comment-composer')) {
      composer.classList.add('lp-comment-composer');
      const input = composer.querySelector('textarea');
      const submit = composer.querySelector('button[type=submit]');
      if(input) {input.placeholder='Write a comment…';input.rows=1;}
      if(submit) {
        submit.setAttribute('aria-label','Send comment');
        submit.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m22 2-7 20-4-9-9-4 20-7ZM22 2 11 13"/></svg>';
        composer.append(submit);
      }
    }
    panel.querySelectorAll('[data-client-comment-id]').forEach(row => {
      if (!row.querySelector('.lp-comment-avatar')) {
        const author = row.querySelector('strong');
        const paragraph = row.querySelector('p');
        if (author && paragraph) {
          const name = author.textContent.trim();
          const avatar = document.createElement('span');
          avatar.className = 'lp-comment-avatar';
          avatar.setAttribute('aria-hidden','true');
          avatar.dataset.tone = String(Array.from(name).reduce((sum,ch)=>sum+ch.charCodeAt(0),0)%4);
          avatar.textContent = name.split(/\s+/).slice(0,2).map(word=>word[0]||'').join('').toUpperCase() || 'G';
          const content = document.createElement('div');
          content.className = 'lp-comment-content';
          const meta = document.createElement('div');
          meta.className = 'lp-comment-meta';
          const nameLine = document.createElement('div');
          nameLine.className = 'lp-comment-name';
          const website = row.dataset.photographer === 'true' && viewer.dataset.photographerWebsite;
          function websiteLink(label) {
            const link = document.createElement('a');
            link.href = website;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.className = 'lp-comment-credit';
            link.setAttribute('aria-label', 'Visit ' + label + ' website (opens in new tab)');
            return link;
          }
          if (website) {
            const nameLink = websiteLink(name);
            nameLink.append(author);
            nameLine.append(nameLink);
          } else nameLine.append(author);
          if(row.dataset.photographer === 'true') {
            const tag = document.createElement('span');
            tag.className = 'lp-comment-role'; tag.textContent = 'Photographer';
            nameLine.append(tag);
          }
          meta.append(nameLine);
          const time = row.querySelector('time') || document.createElement('time');
          const date = new Date(row.dataset.createdAt || '');
          if(!Number.isNaN(date.getTime())) {
            time.dateTime = date.toISOString();
            const today = new Date(), yesterday = new Date();
            yesterday.setDate(today.getDate()-1);
            const clock = date.toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit'});
            time.textContent = date.toDateString() === today.toDateString() ? 'Today at '+clock : date.toDateString() === yesterday.toDateString() ? 'Yesterday at '+clock : date.toLocaleDateString('en-US',{month:'short',day:'numeric',year:'numeric'})+' · '+clock;
          }
          if(time.textContent) meta.append(time);
          const actions = document.createElement('div');
          actions.className = 'lp-comment-actions';
          const deletion = row.querySelector('[data-client-comment-delete]');
          if(deletion) actions.append(deletion);
          content.append(meta, paragraph, actions);
          row.replaceChildren(avatar, content);
        }
      }
      const deleteControl = row.querySelector('[data-client-comment-delete]');
      const deleteButton = deleteControl?.matches('button') ? deleteControl : deleteControl?.querySelector('button');
      if(deleteButton && !deleteButton.classList.contains('lp-comment-trash')) {
        deleteButton.classList.add('lp-comment-trash');
        deleteButton.setAttribute('aria-label','Delete comment');
        deleteButton.title='Delete comment';
        deleteButton.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/></svg>';
      }
      if(row.querySelector('[data-comment-like]') || !viewer.hasAttribute('data-can-like-comments')) return;
      const button=document.createElement('button');
      button.type='button'; button.dataset.commentLike='';
      renderCommentLike(button,row.dataset.liked==='true',row.dataset.likes||'0');
      (row.querySelector('.lp-comment-actions') || row).prepend(button);
    });
  }
  viewer.addEventListener('click', async event => {
    const button=event.target.closest('[data-comment-like]');
    if(!button || button.disabled || !panel) return;
    const row=button.closest('[data-client-comment-id]');
    const form=panel.querySelector('[data-comment-form]');
    if(!form) return;
    const url=new URL(form.action);
    url.pathname=url.pathname.replace(/comment\/$/,'comment-like/');
    button.disabled=true;
    try {
      const response=await fetch(url,{method:'POST',credentials:'same-origin',headers:{'X-CSRFToken':viewer.querySelector('[name=csrfmiddlewaretoken]').value},body:new URLSearchParams({comment_id:row.dataset.clientCommentId,liked:String(button.getAttribute('aria-pressed')!=='true')})});
      if(!response.ok) throw Error();
      const data=await response.json();
      row.dataset.liked=String(data.liked);
      row.dataset.likes=String(data.count);
      renderCommentLike(button,data.liked,data.count);
    } catch { status.textContent='Unable to update comment like'; }
    finally {button.disabled=false;}
  });
  function comments(show) {
    aside.hidden = !show;
    commentButton.setAttribute('aria-expanded', String(show));
    if (show) panel?.querySelector('textarea')?.focus();
    else commentButton.focus();
  }
  function size() {
    if (!current) return;
    const link = current.querySelector('[data-photo-download]');
    if (!link) return;
    const url = new URL(link.href);
    const selected = viewer.querySelector('[name="viewer-size"]').value;
    url.searchParams.set('size', selected);
    viewer.querySelector('[data-viewer-download-label]').textContent = 'Download ' + selected.charAt(0).toUpperCase() + selected.slice(1);
    download.href = url.href;
  }
  const status = viewer.querySelector('[data-viewer-status]');
  const scroll = viewer.querySelector('.lp-viewer-scroll');
  const media = image.parentElement;
  let zoom = 1, pinch = null;
  function setZoom(value, anchor) {
    zoom = Math.max(1, Math.min(4, value));
    const width = scroll.clientWidth, height = scroll.clientHeight;
    if (width && height && image.naturalWidth && image.naturalHeight) {
      const rect = scroll.getBoundingClientRect();
      const x = anchor ? anchor.clientX - rect.left : width / 2;
      const y = anchor ? anchor.clientY - rect.top : height / 2;
      const oldWidth = media.offsetWidth, oldHeight = media.offsetHeight;
      const fx = oldWidth ? (scroll.scrollLeft + x - Math.max(0, (width-oldWidth)/2))/oldWidth : .5;
      const fy = oldHeight ? (scroll.scrollTop + y - Math.max(0, (height-oldHeight)/2))/oldHeight : .5;
      const fit = Math.min(width / image.naturalWidth, height / image.naturalHeight);
      const w = image.naturalWidth * fit * zoom, h = image.naturalHeight * fit * zoom;
      media.style.setProperty('--viewer-width', Math.floor(w) + 'px');
      media.style.setProperty('--viewer-height', Math.floor(h) + 'px');
      scroll.scrollLeft = zoom === 1 ? 0 : Math.max(0, fx*w-x+Math.max(0,(width-w)/2));
      scroll.scrollTop = zoom === 1 ? 0 : Math.max(0, fy*h-y+Math.max(0,(height-h)/2));
    }
    scroll.toggleAttribute('data-zoomed', zoom > 1);
    viewer.querySelector('[data-zoom-level]').textContent = Math.round(zoom * 100) + '%';
    viewer.querySelector('[data-zoom-out]').disabled = zoom <= 1;
    viewer.querySelector('[data-zoom-in]').disabled = zoom >= 4;
  }
  new ResizeObserver(() => { if (viewer.open) setZoom(zoom); }).observe(scroll);
  scroll.addEventListener('wheel', e => {
    if (!viewer.open) return;
    e.preventDefault();
    setZoom(zoom * Math.exp(-e.deltaY * .002), e);
  }, {passive:false});
  scroll.addEventListener('dblclick', e => setZoom(zoom > 1 ? 1 : 2, e));
  let drag = null;
  scroll.addEventListener('pointerdown', e => {
    if (e.pointerType !== 'mouse' || e.button !== 0 || zoom <= 1) return;
    drag = {x:e.clientX,y:e.clientY,left:scroll.scrollLeft,top:scroll.scrollTop};
    scroll.setPointerCapture(e.pointerId);
    scroll.setAttribute('data-dragging','');
    e.preventDefault();
  });
  scroll.addEventListener('pointermove', e => {
    if (!drag) return;
    scroll.scrollLeft = drag.left + drag.x - e.clientX;
    scroll.scrollTop = drag.top + drag.y - e.clientY;
  });
  for (const event of ['pointerup','pointercancel','lostpointercapture']) {
    scroll.addEventListener(event, () => {drag=null;scroll.removeAttribute('data-dragging');});
  }
  viewer.querySelector('[data-zoom-in]').onclick = () => setZoom(zoom + .25);
  viewer.querySelector('[data-zoom-out]').onclick = () => setZoom(zoom - .25);
  viewer.querySelector('[data-zoom-fit]').onclick = () => setZoom(1);
  image.addEventListener('load', () => { setZoom(zoom); status.textContent = ''; if (current && viewer.open) recordView(current); });
  image.addEventListener('error', () => { status.textContent = 'High-resolution preview unavailable. Reopen to retry.'; });
  const distance = touches => Math.hypot(touches[0].clientX-touches[1].clientX,touches[0].clientY-touches[1].clientY);
  scroll.addEventListener('touchstart', e => { if(e.touches.length===2) pinch={distance:distance(e.touches),zoom}; }, {passive:true});
  scroll.addEventListener('touchmove', e => { if(pinch && e.touches.length===2){e.preventDefault();setZoom(pinch.zoom*distance(e.touches)/Math.max(1,pinch.distance));} }, {passive:false});
  scroll.addEventListener('touchend', () => {pinch=null;});
  scroll.addEventListener('touchcancel', () => {pinch=null;});
  const viewed = new Set();
  async function loadCounts(photo, countsOnly) {
    const url = photo.querySelector('[data-view-url]')?.dataset.viewUrl;
    const csrf = viewer.querySelector('[name=csrfmiddlewaretoken]')?.value ||
      document.querySelector('[name=csrfmiddlewaretoken]')?.value;
    if (!url || !csrf || (!countsOnly && viewed.has(url))) return;
    if (!countsOnly) viewed.add(url);
    try {
      const response = await fetch(url, {
        method: 'POST', mode: 'same-origin', redirect: 'error', credentials: 'same-origin',
        headers: {'X-CSRFToken': csrf},
        body: new URLSearchParams({
          counts_only:countsOnly ? '1' : '0', include_shares:photo.querySelector('[data-share-count]') ? '1' : '0',
          device:innerWidth < 600 ? 'mobile' : innerWidth < 1024 ? 'tablet' : 'desktop'
        })
      });
      if (!response.ok) throw new Error('Counts unavailable');
      const data = await response.json();
      if (Number.isSafeInteger(data.share_count)) displayShares(photo, data.share_count);
      for (const kind of ['view', 'download']) {
        const value = data[kind + '_count'];
        if (!Number.isSafeInteger(value) || value < 0) continue;
        photo.querySelectorAll('[data-' + kind + '-count]').forEach(badge => {
          if (value >= Number(badge.textContent)) {
            badge.textContent = String(value);
            badge.classList.toggle('is-empty', !value);
          }
        });
      }
      return data.download_count;
    } catch {
      if (!countsOnly) viewed.delete(url);
    }
  }
  function recordView(photo) { loadCounts(photo, false); }
  viewer.addEventListener('lp:batch-exported', async event => {
    for (const card of event.detail) {
      if (card.isConnected && card.querySelector('[data-download-count]')) await loadCounts(card, true);
    }
  });

  // Keep native streaming, including originals. Only the server confirms downloads.
  const refreshes = new WeakMap();
  document.addEventListener('click', event => {
    const link = event.target.closest('a[data-photo-download],a[data-viewer-download],a[data-viewer-original]');
    if (!link || event.defaultPrevented) return;
    const photo = viewer.contains(link) ? current : link.closest('[data-client-photo]');
    const badge = photo?.querySelector('[data-download-count]');
    if (!badge) return;
    const before = Number(badge.textContent);
    const pending = {};
    refreshes.set(photo, pending);
    async function refresh(attempt) {
      if (!photo.isConnected || refreshes.get(photo) !== pending) return;
      const total = await loadCounts(photo, true);
      if (total <= before && attempt < 3) setTimeout(() => refresh(attempt + 1), 1000 * 2 ** attempt);
    }
    setTimeout(() => refresh(0), 650);
  });
  function open(photo, showComments, trigger) {
    restore(); current = photo; opener = trigger || opener;
    setZoom(1);
    const preview = photo.querySelector('[data-full-view]')?.dataset.src;
    image.removeAttribute('src');
    media.style.setProperty('--viewer-width','0px');
    media.style.setProperty('--viewer-height','0px');
    status.textContent = preview ? 'Loading preview…' : 'Preview unavailable';
    const version = ++previewVersion;
    if (preview) {
      const photoId = photo.querySelector("[data-gallery-thumbnail]")?.dataset.galleryThumbnail;
      Promise.resolve(window.lumisFreshPreview ? window.lumisFreshPreview(preview, photoId) : preview)
        .then(src => { if (version === previewVersion && current === photo && viewer.open) image.src = src; })
        .catch(() => { if (version === previewVersion && current === photo) status.textContent = "Preview unavailable. Reopen to retry."; });
    }
    panel = photo.querySelector('[data-comment-panel]');
    if (panel) {
      home = document.createComment('comment panel home'); panel.before(home);
      panel.dataset.viewerPhotoId = photo.id; panel.hidden = false;
      viewer.querySelector('[data-viewer-thread]').append(panel);
      decorateComments();
    }
    commentButton.hidden = !panel;
    favoriteButton.hidden = !photo.querySelector('[data-favorite-form]');
    const link = photo.querySelector('[data-photo-download]');
    viewer.dataset.selectedPhoto = photo.id.replace(/^photo-/, '');
    viewer.dispatchEvent(new CustomEvent('lp:photo-selection', {detail: link?.dataset.photoExport || ''}));
    download.hidden = !link; viewer.querySelector('[data-viewer-download-group]').hidden = !link;
    const originalLink = photo.querySelector('[data-photo-download][href*="original"]');
    original.hidden = !originalLink; if (originalLink) original.href = originalLink.href;
    viewer.querySelector('.lp-viewer-download-menu').open = false;
    size(); counts(); aside.hidden = !(showComments && panel);
    commentButton.setAttribute('aria-expanded', String(!aside.hidden));
    if (!viewer.open) viewer.showModal();
    requestAnimationFrame(() => setZoom(zoom));
    if (showComments) panel?.querySelector('textarea')?.focus();
  }
  // Capture before design-specific legacy lightbox/comment handlers.
  document.addEventListener('click', function (event) {
    const trigger = event.target.closest('[data-grid-share], [data-full-view], [data-comment-toggle], [data-client-photo] > a:not([data-photo-download])');
    const photo = trigger?.closest('[data-client-photo]');
    if (!photo) return;
    event.preventDefault(); event.stopImmediatePropagation();
    open(photo, trigger.hasAttribute('data-comment-toggle'), trigger);
    if (trigger.hasAttribute('data-grid-share')) viewer.querySelector('[data-viewer-share]')?.click();
  }, true);
  commentButton.addEventListener('click', () => comments(aside.hidden));
  viewer.querySelector('[data-viewer-comments-close]').addEventListener('click', () => comments(false));
  favoriteButton.addEventListener('click', () => current?.querySelector('[data-favorite-form]')?.requestSubmit());
  viewer.querySelectorAll('[name="viewer-size"]').forEach(input => input.addEventListener('change', size));
  function step(delta) {
    const photos = Array.from(document.querySelectorAll('[data-client-photo]')).filter(photo => !photo.hidden);
    const index = photos.indexOf(current), next = photos[index + delta];
    if (next) open(next, !aside.hidden);
  }
  viewer.querySelector('[data-viewer-prev]').addEventListener('click', () => step(-1));
  viewer.querySelector('[data-viewer-next]').addEventListener('click', () => step(1));
  viewer.addEventListener('keydown', event => {
    if (event.target.matches('textarea,input') || viewer.querySelector('[data-photo-panel][open]')) return;
    if (event.key === 'ArrowLeft') step(-1);
    if (event.key === 'ArrowRight') step(1);
  });
  document.addEventListener('DOMContentLoaded', () => {
    const target = viewer.dataset.linkedPhoto;
    if (!target) return;
    const photo = document.getElementById('photo-' + target);
    const trigger = photo?.querySelector('[data-full-view]');
    if (!trigger) return;
    if (document.querySelector('[data-browser][hidden]')) {
      document.querySelector('[data-open-gallery][data-filter="all"]')?.click();
    }
    open(photo, false, trigger);
  }, {once: true});
  function close() { restore(); viewer.close(); }
  viewer.querySelector('[data-photo-lightbox-close]').addEventListener('click', close);
  viewer.addEventListener('click', event => { if (event.target === viewer) close(); });
  viewer.addEventListener('cancel', restore);
  viewer.addEventListener('close', () => { previewVersion++; image.removeAttribute('src'); restore(); opener?.focus(); });
  document.addEventListener('lumispixel:favorite-changed', counts);
  document.addEventListener('lumispixel:comment-submitted', () => {counts();decorateComments();});
  new MutationObserver(() => {if(panel) decorateComments();}).observe(aside,{childList:true,subtree:true});
  new MutationObserver(counts).observe(document.querySelector('main'), {subtree: true, characterData: true, childList: true});
})();
