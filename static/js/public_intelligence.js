/* HP5: static illustrative interactions only; no API or upload. */
(() => {
  'use strict';
  const root = document.querySelector('[data-lpp-intelligence]');
  if (!root) return;
  const tabs = [...root.querySelectorAll('[data-intel-tab]')];
  const panels = [...root.querySelectorAll('[data-intel-panel]')];
  const status = root.querySelector('[data-intel-status]');
  const controls = root.querySelector('[data-intel-tabs]');
  const fallback = root.querySelector('[data-intel-fallback]');
  if (!tabs.length || tabs.length !== panels.length || !status || !controls || !fallback) return;
  let active = -1;
  function select(index, announce = true) {
    if (index === active) return;
    active = index;
    const key = tabs[index].dataset.intelTab;
    tabs.forEach(t => t.setAttribute('aria-pressed', String(t.dataset.intelTab === key)));
    panels.forEach(p => { p.hidden = p.dataset.intelPanel !== key; });
    if (announce) status.textContent = tabs[index].querySelector('strong').textContent + ' preview selected';
  }
  tabs.forEach((tab, index) => {
    tab.addEventListener('click', () => select(index));
    tab.addEventListener('keydown', event => {
      if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
      event.preventDefault();
      const target = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 :
        (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
      select(target);
      tabs[target].focus();
    });
  });
  const queries = [...root.querySelectorAll('[data-intel-query]')];
  const results = [...root.querySelectorAll('[data-intel-results]')];
  const queryLabel = root.querySelector('[data-intel-query-label]');
  queries.forEach(q => q.addEventListener('click', () => {
    queries.forEach(b => b.setAttribute('aria-pressed', String(b === q)));
    results.forEach(r => { r.hidden = r.dataset.intelResults !== q.dataset.intelQuery; });
    queryLabel.textContent = q.textContent;
    status.textContent = 'Curated examples for ' + q.textContent;
  }));
  const keepers = [...root.querySelectorAll('[data-intel-keeper]')];
  const count = root.querySelector('[data-intel-count]');
  keepers.forEach(button => {
    button.disabled = false;
    button.addEventListener('click', () => {
      const next = button.getAttribute('aria-pressed') !== 'true';
      button.setAttribute('aria-pressed', String(next));
      button.querySelector('[data-intel-keeper-label]').textContent = next ? 'Keep' : 'Review';
      count.textContent = keepers.filter(b => b.getAttribute('aria-pressed') === 'true').length + ' of ' + keepers.length + ' selected';
      status.textContent = count.textContent;
    });
  });
  const range = root.querySelector('[data-intel-range]');
  const compare = root.querySelector('[data-intel-compare]');
  if (range && compare) {
    let frame = null;
    const render = () => {
      frame = null;
      const value = range.value + '%';
      if (compare.style.getPropertyValue('--split').trim() !== value) compare.style.setProperty('--split', value);
    };
    // Pointer input can arrive faster than the screen refreshes. Coalesce
    // preview writes, but flush the final value on commit (keyboard included).
    range.addEventListener('input', () => {
      if (frame === null) frame = requestAnimationFrame(render);
    });
    range.addEventListener('change', () => {
      if (frame !== null) cancelAnimationFrame(frame);
      render();
    });
  }
  root.querySelectorAll('[data-intel-interactive]').forEach(el => { el.hidden = false; });
  select(0, false);
  controls.hidden = false;
  fallback.hidden = true;
})();
