(() => {
  'use strict';
  const bar = document.querySelector('[data-engagement-toolbar]');
  if (!bar) return;
  const panels = [...bar.querySelectorAll('[data-le-panel]')];
  const albumRow = bar.querySelector('.le-albums');
  const nav = albumRow.querySelector('nav');
  const albums = [...nav.children];
  const albumButton = albumRow.querySelector('[data-le-panel="albums"]');
  const albumList = bar.querySelector('#le-album-list');
  let mobileAlbums = false;
  const more = albumRow.querySelector('details');
  const menu = more.querySelector('.le-menu');
  const narrow = matchMedia('(max-width:940px)');
  const grid = document.querySelector('[data-photo-grid],[data-grid],.lp-client-gallery__grid');
  const slider = bar.querySelector('input[type=range]');
  const reveal = element => {
    if (!element) return;
    const row = element.parentElement;
    const dx = element.getBoundingClientRect().left - row.getBoundingClientRect().left;
    if (dx < 0 || dx + element.offsetWidth > row.clientWidth) row.scrollLeft += dx - 10;
  };
  function updateAlbumEdges() {
    if (!albumList || albumList.hidden) return;
    const left = Math.abs(albumList.scrollLeft);
    albumList.classList.toggle('has-left', left > 1);
    albumList.classList.toggle('has-right', left + albumList.clientWidth < albumList.scrollWidth - 1);
  }
  if (albumList) {
    albumList.addEventListener('scroll', updateAlbumEdges, {passive:true});
    new ResizeObserver(updateAlbumEdges).observe(albumList);
  }
  function layoutAlbums() {
    if (!albumRow.clientWidth) return;
    more.hidden = true;
    more.open = false;
    if (albumButton && narrow.matches) {
      if (!mobileAlbums) {
        mobileAlbums = true;
        albumList.append(...albums.slice(1));
        albumButton.hidden = false;
        if (albumList.querySelector('[aria-current]')) {
          showPanel(albumButton);
        }
      }
      reveal(albumList.querySelector('[aria-current]'));
      updateAlbumEdges();
      return;
    }
    if (mobileAlbums) {
      mobileAlbums = false;
      albumButton.hidden = true;
      albumButton.setAttribute('aria-expanded', 'false');
      albumList.hidden = true;
    }
    nav.append(...albums);
    if (narrow.matches) {
      reveal(nav.querySelector('[aria-current]'));
      return;
    }
    const widths = albums.map(link => link.getBoundingClientRect().width);
    if (widths.reduce((a,b) => a+b,0) <= albumRow.clientWidth) return;
    more.hidden = false;
    let room = albumRow.clientWidth - more.offsetWidth - widths[0] - 3;
    const selected = albums.findIndex(link => link.hasAttribute('aria-current'));
    if (selected > 0 && widths[selected] <= room) room -= widths[selected];
    else if (selected > 0) menu.append(albums[selected]);
    albums.forEach((link,i) => {
      if (!i || i === selected) return;
      if (widths[i] <= room) room -= widths[i];
      else menu.append(link);
    });
    more.hidden = !menu.children.length;
  }
  narrow.addEventListener('change', layoutAlbums);
  new ResizeObserver(layoutAlbums).observe(albumRow);
  document.fonts?.ready.then(layoutAlbums);
  function columns() {
    if (!grid) return;
    const value = slider.value;
    slider.setAttribute('aria-valuetext', value + ' columns');
    grid.style.setProperty('--columns', value, 'important');
    grid.style.setProperty('--ms-gallery-columns', value);
    grid.style.setProperty('--lp-mobile-columns', value);
    if (grid.classList.contains('ms-grid')) grid.style.columnCount = value;
    else grid.style.gridTemplateColumns = 'repeat(' + value + ',minmax(0,1fr))';
  }
  function sizeGrid() {
    slider.max = narrow.matches ? 3 : 6;
    slider.min = narrow.matches ? 1 : 2;
    slider.value = narrow.matches ? 2 : 4;
    columns();
  }
  slider.addEventListener('input', columns);
  narrow.addEventListener('change', sizeGrid);
  sizeGrid();
  function showPanel(button) {
    for (const other of panels) {
      const active = other === button;
      other.setAttribute('aria-expanded', String(active));
      document.getElementById(other.getAttribute('aria-controls')).hidden = !active;
    }
    reveal(bar.querySelector('.le-dark:not([hidden]) [aria-current]'));
    updateAlbumEdges();
  }
  for (const button of panels) {
    button.onclick = () => {
      const opening = button.getAttribute('aria-expanded') !== 'true';
      showPanel(opening ? button : null);
      if (opening && button !== albumButton) refresh();
    };
  }
  reveal(bar.querySelector('.le-dark [aria-current]'));
  document.addEventListener('click', event => {
    for (const details of bar.querySelectorAll('details[open]')) {
      if (!details.contains(event.target)) details.open = false;
    }
  });
  bar.addEventListener('keydown', event => {
    if (event.key !== 'Escape') return;
    const details = bar.querySelector('details[open]');
    if (details) {
      details.open = false;
      details.querySelector('summary').focus();
    } else bar.querySelector('[aria-expanded=true]')?.click();
  });
  let timer, version = 0;
  async function refresh() {
    if (document.querySelector("[data-preview-viewer]")) return;
    if (!bar.querySelector('.le-dark:not(#le-album-list):not([hidden])')) return;
    const id = ++version;
    const url = new URL(location.href);
    url.searchParams.set('engagement_counts','1');
    url.searchParams.delete('photo');
    try {
      const response = await fetch(url, {mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error'});
      if (!response.ok || !response.headers.get('Content-Type')?.includes('application/json')) return;
      const data = await response.json();
      if (id !== version) return;
      for (const [key,records] of [['total',data.totals],['mine',data.activities]]) {
        const counts = new Map(records.map(([name,,n]) => [name,n]));
        for (const el of bar.querySelectorAll('[data-'+key+']')) {
          const count = counts.get(el.dataset[key]);
          el.parentElement.hidden = count === undefined;
          if (count !== undefined) el.textContent = count.toLocaleString();
        }
      }
    } catch { /* Keep the authorized server-rendered values when offline. */ }
  }
  function schedule() {
    clearTimeout(timer);
    timer = setTimeout(refresh, 350);
  }
  document.addEventListener('lumispixel:favorite-changed', event => {
    if (bar.dataset.active === 'favorites' && !event.detail.favorited) {
      queueMicrotask(() => { if (event.detail.photo) event.detail.photo.hidden = true; });
    }
    schedule();
  });
  document.addEventListener('lumispixel:comment-submitted',schedule);
  const viewer = document.querySelector('.lp-viewer');
  for (const name of ['close','lp:share-counts','lp:downloads-remaining','lp:batch-exported']) {
    viewer?.addEventListener(name,schedule);
  }
  window.addEventListener('focus',schedule);
})();
