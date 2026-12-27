(() => {
  const root = document.querySelector('#photo-studio');
  if (!root) return;
  const find = selector => root.querySelector(selector);
  const bar = find('[data-photo-bulk]');
  const mode = find('[data-select-mode]');
  const more = find('[data-photo-more]');
  const grid = find('[data-photo-grid]');
  const dialog = find('.lp-adjust');
  const form = dialog.querySelector('form');
  const images = find('.lp-adjust-images');

  // The existing selection controller owns IDs, limits and cross-page state.
  function setMode(on) {
    root.classList.toggle('is-selecting', on);
    if (mode) {
      mode.textContent = on ? 'Cancel' : 'Select';
      mode.setAttribute('aria-pressed', String(on));
    }
    more.setAttribute('aria-expanded', 'false');
  }
  new MutationObserver(() => setMode(!bar.hidden)).observe(bar, {
    attributes: true, attributeFilter: ['hidden']
  });
  setMode(!bar.hidden);
  mode?.addEventListener('click', () => {
    const on = !root.classList.contains('is-selecting');
    if (!on) find('[data-bulk-clear]').click();
    setMode(on);
  });
  more.addEventListener('click', () => {
    more.setAttribute('aria-expanded', String(more.getAttribute('aria-expanded') !== 'true'));
  });
  document.addEventListener('click', event => {
    if (!more.contains(event.target)) more.setAttribute('aria-expanded', 'false');
  });
  bar.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      more.setAttribute('aria-expanded', 'false');
      more.focus();
    }
  });

  function preview(cards, batch) {
    form.reset();
    images.replaceChildren();
    const count = find('[data-photo-count]').textContent;
    find('#adjust-title').textContent = batch ? 'Batch edit' : 'Edit photo';
    find('[data-adjust-scope]').textContent = batch
      ? count + ' selected · Previewing ' + cards.length + ' on this page'
      : cards[0].querySelector('img').alt;
    for (const card of cards) {
      const source = card.querySelector('img');
      const copy = new Image();
      copy.alt = source.alt;
      copy.loading = 'lazy';
      copy.onerror = () => copy.replaceWith(document.createTextNode('Preview unavailable'));
      copy.src = source.currentSrc || source.src;
      images.append(copy);
    }
    if (!cards.length) {
      images.textContent = 'Go to a page with selected photos to preview adjustments.';
    }
    for (const control of form.querySelectorAll('input,select')) control.disabled = !cards.length;
    dialog.showModal();
  }
  dialog.addEventListener('close', () => images.replaceChildren());
  const teaser = find('.lp-teaser');
  let pendingCard;
  teaser.querySelector('.lp-dismiss').addEventListener('click', () => teaser.close());
  teaser.addEventListener('close', () => {
    if (teaser.open) return;
    pendingCard = null;
    teaser.querySelectorAll('img').forEach(img => img.removeAttribute('src'));
  });
  teaser.querySelector('.lp-try').addEventListener('click', () => {
    const card = pendingCard;
    teaser.close();
    preview([card], false);
  });
  grid.addEventListener('click', event => {
    const card = event.target.closest('.lp-photo-card');
    if (!card) return;
    if (event.target.closest('.lp-edit-photo')) {
      pendingCard = card;
      const source = card.querySelector('img');
      teaser.querySelectorAll('img').forEach(img => { img.src = source.currentSrc || source.src; });
      teaser.showModal();
      return;
    }
    if (event.target.matches('.lp-photo-card__media > img')) {
      card.querySelector(root.classList.contains('is-selecting') ?
        '[data-photo-check]' : '[data-photo-preview]').click();
    }
  });
  find('[data-edit-batch]').addEventListener('click', () => {
    preview([...grid.querySelectorAll('[data-photo-check]:checked')].map(c => c.closest('article')), true);
  });
  const presets = {Original:[100,100,100], Vivid:[105,115,130], Soft:[108,88,90], Monochrome:[100,115,0]};
  const sliders = [...form.querySelectorAll('input[type=range]')];
  form.addEventListener('input', event => {
    if (event.target.name === 'preset') {
      const values = presets[event.target.value];
      sliders.forEach((slider, i) => slider.value = values[i]);
    } else form.elements.preset.selectedIndex = -1;
    const [light, contrast, color] = sliders.map(slider => slider.value);
    images.style.filter = 'brightness('+light+'%) contrast('+contrast+'%) saturate('+color+'%)';
  });
  form.addEventListener('reset', () => images.style.removeProperty('filter'));
})();
