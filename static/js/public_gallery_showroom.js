/* HP7: ephemeral showroom state; no network/API/storage writes. */
(() => {
  'use strict';
  const root = document.querySelector('[data-lpp-showroom]');
  if (!root) return;
  const gallery = root.querySelector('[data-showroom-gallery]');
  const designs = [...root.querySelectorAll('[data-showroom-design]')];
  const descriptions = [...root.querySelectorAll('[data-showroom-description]')];
  const filters = [...root.querySelectorAll('[data-showroom-filter]')];
  const photos = [...root.querySelectorAll('[data-showroom-photo]')];
  const label = root.querySelector('[data-showroom-layout-label]');
  const count = root.querySelector('[data-showroom-count]');
  const favoriteCount = root.querySelector('[data-showroom-favorite-count]');
  const empty = root.querySelector('[data-showroom-empty]');
  const status = root.querySelector('[data-showroom-status]');
  if (!gallery || !designs.length || !filters.length || !photos.length || !label || !count || !favoriteCount || !empty || !status) return;
  let filter = 'all';
  const selected = photo => photo.dataset.favorite === 'true';
  function update(announce = true) {
    filters.forEach(button => button.setAttribute('aria-pressed', String(button.dataset.showroomFilter === filter)));
    photos.forEach(photo => { photo.hidden = filter === 'favorites' ? !selected(photo) : filter !== 'all' && photo.dataset.album !== filter; });
    const visible = photos.filter(photo => !photo.hidden).length;
    count.textContent = visible + (visible === 1 ? ' photo' : ' photos');
    favoriteCount.textContent = String(photos.filter(selected).length);
    empty.hidden = visible !== 0;
    if (announce) status.textContent = count.textContent + ' shown; ' + favoriteCount.textContent + ' favorites';
  }
  function selectDesign(index, focus = false) {
    const button = designs[index];
    gallery.dataset.layout = button.dataset.showroomDesign;
    designs.forEach(item => item.setAttribute('aria-pressed', String(item === button)));
    descriptions.forEach(item => { item.hidden = item.dataset.showroomDescription !== button.dataset.showroomDesign; });
    label.textContent = button.querySelector('strong').textContent;
    status.textContent = label.textContent + ' layout selected';
    if (focus) button.focus();
  }
  designs.forEach((button, index) => {
    button.disabled = false;
    button.addEventListener('click', () => selectDesign(index));
    button.addEventListener('keydown', event => {
      if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
      event.preventDefault();
      const target = event.key === 'Home' ? 0 : event.key === 'End' ? designs.length - 1 :
        (index + (event.key === 'ArrowRight' ? 1 : -1) + designs.length) % designs.length;
      selectDesign(target, true);
    });
  });
  filters.forEach(button => button.addEventListener('click', () => { filter = button.dataset.showroomFilter; update(); }));
  photos.forEach(photo => {
    const button = photo.querySelector('[data-showroom-favorite]');
    button.hidden = false;
    button.addEventListener('click', () => {
      const next = !selected(photo);
      photo.dataset.favorite = String(next);
      button.setAttribute('aria-pressed', String(next));
      button.querySelector('i').className = next ? 'bi bi-heart-fill' : 'bi bi-heart';
      if (!next && filter === 'favorites') filters.find(item => item.dataset.showroomFilter === 'favorites').focus();
      update();
    });
  });
  root.querySelectorAll('[data-showroom-interactive]').forEach(item => { item.hidden = false; });
  update(false);
  const viewer = root.querySelector('[data-showroom-viewer]');
  if (!viewer || typeof viewer.showModal !== 'function') return;
  const large = viewer.querySelector('[data-showroom-large]');
  const title = viewer.querySelector('h3');
  const position = viewer.querySelector('[data-showroom-viewer-count]');
  const prev = viewer.querySelector('[data-showroom-prev]');
  const next = viewer.querySelector('[data-showroom-next]');
  const close = viewer.querySelector('[data-showroom-close]');
  const viewerStatus = viewer.querySelector('[data-showroom-viewer-status]');
  let visible = [], active = 0, opener = null;
  function show(index) {
    active = Math.max(0, Math.min(visible.length - 1, index));
    const image = visible[active].querySelector('img');
    large.src = visible[active].querySelector('[data-showroom-open]').href;
    large.alt = image.alt;
    title.textContent = image.alt;
    position.textContent = (active + 1) + ' / ' + visible.length;
    // Move focus before disabling its current control: some browsers
    // otherwise blur the button immediately and lose the focus reference.
    if ((active === 0 && document.activeElement === prev) ||
        (active === visible.length - 1 && document.activeElement === next)) close.focus();
    prev.disabled = active === 0;
    next.disabled = active === visible.length - 1;
    if (viewerStatus) viewerStatus.textContent = image.alt + ', photo ' + (active + 1) + ' of ' + visible.length;
  }
  photos.forEach(photo => {
    const link = photo.querySelector('[data-showroom-open]');
    link.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      opener = link;
      visible = photos.filter(item => !item.hidden);
      show(visible.indexOf(photo));
      viewer.showModal();
      close.focus();
    });
  });
  prev.addEventListener('click', () => { show(active - 1); if (prev.disabled) close.focus(); });
  next.addEventListener('click', () => { show(active + 1); if (next.disabled) close.focus(); });
  close.addEventListener('click', () => viewer.close());
  viewer.addEventListener('keydown', event => {
    if (event.key === 'ArrowLeft') { event.preventDefault(); show(active - 1); }
    if (event.key === 'ArrowRight') { event.preventDefault(); show(active + 1); }
  });
  viewer.addEventListener('close', () => { large.removeAttribute('src'); if (opener && !opener.closest('[hidden]')) opener.focus(); });
})();
