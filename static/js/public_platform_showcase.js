/* HP4: user-controlled illustrative preview; no private API calls. */
(() => {
  'use strict';
  const root = document.querySelector('[data-lpp-showcase]');
  if (!root) return;
  const tabs = root.querySelector('[data-lpp-showcase-tabs]');
  const fallback = root.querySelector('[data-lpp-showcase-fallback]');
  const status = root.querySelector('[data-lpp-showcase-status]');
  const buttons = [...root.querySelectorAll('[data-lpp-module]')];
  const panels = [...root.querySelectorAll('[data-lpp-module-panel]')];
  if (!tabs || !fallback || !status || !buttons.length || buttons.length !== panels.length) return;
  const links = [...root.querySelectorAll('[data-lpp-module-link]')];
  let active = -1;
  function select(index, announce = true) {
    if (index === active) return;
    active = index;
    const key = buttons[index].dataset.lppModule;
    buttons.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.lppModule === key)));
    panels.forEach(p => { p.hidden = p.dataset.lppModulePanel !== key; });
    links.forEach(a => a.classList.toggle('is-current', a.dataset.lppModuleLink === key));
    if (announce) status.textContent = buttons[index].textContent.trim() + ' preview selected';
  }
  buttons.forEach((button, index) => {
    button.addEventListener('click', () => select(index));
    button.addEventListener('keydown', event => {
      if (!['ArrowLeft','ArrowRight','Home','End'].includes(event.key)) return;
      event.preventDefault();
      const target = event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 :
        (index + (event.key === 'ArrowRight' ? 1 : -1) + buttons.length) % buttons.length;
      select(target);
      buttons[target].focus();
    });
  });
  select(0, false);
  tabs.hidden = false;
  fallback.hidden = true;
})();
