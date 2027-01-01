(() => {
  const root = document.querySelector('.cw');
  if (!root) return;
  const filterPanel = root.querySelector('.cw-filters');
  const compact = matchMedia('(max-width:680px)');
  const updateFilters = () => { filterPanel.open = !compact.matches; };
  updateFilters();
  compact.addEventListener('change', updateFilters);
  const all = root.querySelector('[data-all]');
  function selection() {
    const boxes = root.querySelectorAll('[name=selected]');
    const checked = root.querySelectorAll('[name=selected]:checked').length;
    root.querySelector('[data-bulk]').hidden = !checked;
    all.indeterminate = checked > 0 && checked < boxes.length;
    all.checked = checked === boxes.length;
  }
  if (all) selection();
  root.querySelector('.cw-grid-form')?.addEventListener('change', selection);
  all?.addEventListener('change', () => {
    root.querySelectorAll('[name=selected]').forEach(box => { box.checked = all.checked; });
  });
  root.querySelector('.cw-grid-form')?.addEventListener('submit', event => {
    if (['archived', 'draft'].includes(event.submitter?.value) &&
        !confirm('Remove this selection from availability? Published stores may lose these offers.')) event.preventDefault();
  });
  const saved = root.querySelector('[data-saved]');
  if (saved) setTimeout(() => saved.remove(), 3800);
  const drawer = root.querySelector('dialog');
  if (!drawer) return;
  drawer.showModal();
  const form = drawer.querySelector('form');
  let dirty = false;
  form.addEventListener('input', () => {
    dirty = true;
    const confirmButton = form.querySelector('[name=confirm]');
    if (confirmButton) {
      confirmButton.removeAttribute('name');
      confirmButton.textContent = 'Preview prices';
      form.querySelector('[data-preview]').remove();
    }
  });
  drawer.addEventListener('cancel', event => {
    event.preventDefault();
    drawer.querySelector('[data-close]').click();
  });
  window.addEventListener('beforeunload', event => {
    if (dirty) { event.preventDefault(); event.returnValue = true; }
  });
  form.addEventListener('submit', event => {
    if (form.ariaBusy === 'true') { event.preventDefault(); return; }
    dirty = false;
    form.ariaBusy = 'true';
    if (event.submitter) event.submitter.textContent = 'Working…';
  });
  drawer.querySelector('[data-preview], .errorlist, [role=alert]')?.scrollIntoView({block:'center'});
})();
