(() => {
  const root = document.querySelector('#photo-studio');
  if (!root) return;
  const find = selector => root.querySelector(selector);
  const bar = find('[data-photo-bulk]');
  const mode = find('[data-select-mode]');
  const more = find('[data-photo-more]');
  const grid = find('[data-photo-grid]');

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

  const teaser = find('.lp-teaser');
  const reveal = teaser.querySelector('.lp-reveal');
  const divider = reveal.querySelector('input');
  function updateSplit() {
    reveal.style.setProperty('--split', divider.value + '%');
  }
  divider.addEventListener('input', updateSplit);
  teaser.querySelector('.lp-dismiss').addEventListener('click', () => teaser.close());
  teaser.addEventListener('close', () => {
    if (teaser.open) return;
    teaser.querySelectorAll('img').forEach(img => img.removeAttribute('src'));
  });
  grid.addEventListener('click', event => {
    const card = event.target.closest('.lp-photo-card');
    if (!card) return;
    if (event.target.closest('.lp-edit-photo')) {
      divider.value = divider.defaultValue;
      updateSplit();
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
})();
