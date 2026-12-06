/* HP6 — progressive enhancement: all chapters remain readable without JS. */
(() => {
  'use strict';
  const root = document.querySelector('[data-lpp-journey]');
  if (!root) return;
  const steps = [...root.querySelectorAll('[data-journey-step]')];
  const panels = [...root.querySelectorAll('[data-journey-panel]')];
  const prev = root.querySelector('[data-journey-prev]');
  const next = root.querySelector('[data-journey-next]');
  const counter = root.querySelector('[data-journey-counter]');
  const progress = root.querySelector('[data-journey-progress]');
  const status = root.querySelector('[data-journey-status]');
  if (!steps.length || steps.length !== panels.length || !prev || !next || !counter || !progress || !status) return;
  const format = n => String(n).padStart(2, '0');
  let active = -1;
  function select(index, announce = true, moveFocus = false) {
    const target = Math.max(0, Math.min(steps.length - 1, index));
    const key = steps[target].dataset.journeyStep;
    if (moveFocus || (active >= 0 && target !== active && panels[active].contains(document.activeElement))) steps[target].focus();
    if (target === active) return;
    active = target;
    steps.forEach((step,i) => step.setAttribute('aria-pressed', String(i === target)));
    panels.forEach(panel => { panel.hidden = panel.dataset.journeyPanel !== key; });
    prev.disabled = target === 0;
    next.disabled = target === steps.length - 1;
    counter.textContent = format(target + 1) + ' / ' + format(steps.length);
    progress.style.width = ((target + 1) / steps.length * 100) + '%';
    progress.parentElement.setAttribute('aria-valuenow', String(target + 1));
    if (announce) status.textContent = 'Chapter ' + (target + 1) + ' of ' + steps.length + ': ' + steps[target].querySelector('strong').textContent;
  }
  steps.forEach((step,i) => {
    step.addEventListener('click', () => select(i));
    step.addEventListener('keydown', event => {
      if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
      event.preventDefault();
      const index = event.key === 'Home' ? 0 : event.key === 'End' ? steps.length - 1 : (i + (event.key === 'ArrowRight' ? 1 : -1) + steps.length) % steps.length;
      select(index, true, true);
    });
  });
  root.querySelectorAll('[data-journey-next-link]').forEach(link => link.addEventListener('click', event => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    const index = steps.findIndex(step => step.dataset.journeyStep === link.dataset.journeyNextLink);
    if (index < 0) return;
    event.preventDefault();
    select(index, true, true);
  }));
  prev.addEventListener('click', () => { const index = active - 1; select(index); if (prev.disabled) steps[active].focus(); });
  next.addEventListener('click', () => { const index = active + 1; select(index); if (next.disabled) steps[active].focus(); });
  const initial = panels.findIndex(panel => '#' + panel.id === window.location.hash);
  root.querySelectorAll('[data-journey-controls]').forEach(el => { el.hidden = false; });
  select(initial < 0 ? 0 : initial, false);
})();
