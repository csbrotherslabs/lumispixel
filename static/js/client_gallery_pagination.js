/* Gallery filters operate on the complete authorized collection, not the DOM page. */
(() => {
  'use strict';
  if (!document.body.hasAttribute('data-gallery-server-filters')) return;
  const current = new URL(location.href);
  const album = current.searchParams.get('album') || '';
  const favorites = document.querySelector('[data-engagement-toolbar]')?.dataset.active === 'favorites' || current.searchParams.get('favorites') === '1';
  const preview = document.body.hasAttribute('data-gallery-preview-only');
  const cinematic = !!document.querySelector('[data-browser]');
  const category = album ? 'album-' + album : 'all';
  function navigate(nextAlbum, nextFavorites) {
    const url = new URL(location.href);
    url.searchParams.delete('page');
    if (cinematic) url.searchParams.delete('activity');
    url.searchParams.delete('photo');
    url.searchParams.delete('thumbnail_refresh');
    url.searchParams.delete('id');
    url.searchParams.delete('variant');
    if (nextAlbum) url.searchParams.set('album', nextAlbum); else url.searchParams.delete('album');
    if (nextFavorites) url.searchParams.set('favorites','1'); else url.searchParams.delete('favorites');
    url.hash = cinematic ? 'photo-browser' : 'photographs';
    location.assign(url.href);
  }
  document.querySelectorAll('[data-filter]').forEach(button => {
    const active = button.dataset.filter === category;
    if (!cinematic) {
      const className = document.querySelector('[data-grid]') ? 'active' : 'is-active';
      button.classList.toggle(className,active);
      button.setAttribute('aria-pressed',String(active));
    }
  });
  document.querySelectorAll('[data-show-favorites], [data-browser-favorites]').forEach(button => {
    button.classList.toggle(document.querySelector('[data-grid]') || cinematic ? 'active' : 'is-active',favorites);
    button.setAttribute('aria-pressed',String(favorites));
  });
  document.addEventListener('click',event => {
    const button=event.target.closest('[data-filter], [data-show-favorites], [data-browser-favorites], [data-open-gallery]');
    if(!button)return;
    if (button.matches('[data-show-favorites], [data-browser-favorites], [data-favorites-only]')) {
      if(preview)return; // Owner preview continues to simulate rather than mutate access.
      event.preventDefault();event.stopImmediatePropagation();
      navigate(button.hasAttribute('data-favorites-only') ? '' : album, button.hasAttribute('data-favorites-only') ? true : !favorites);
    } else if(button.hasAttribute('data-filter')){
      const value=button.dataset.filter;
      const next=value==='all'?'':value.match(/^album-([0-9]+)$/)?.[1];
      if(next===undefined)return;
      if(cinematic && next===album && !favorites)return; // Existing stage/browser transition.
      event.preventDefault();event.stopImmediatePropagation();
      navigate(next, cinematic ? false : favorites);
    }
  },true);
  // Removing a favorite on a filtered page must not reveal a photo outside
  // that filter, even when the design's local interaction handler runs.
  document.addEventListener('lumispixel:favorite-changed',()=>{
    if(favorites)queueMicrotask(()=>document.querySelectorAll('[data-client-photo]').forEach(photo=>{
      if(photo.dataset.favorite!=='true')photo.hidden=true;
    }));
  });
})();
