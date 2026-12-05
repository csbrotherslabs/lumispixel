/* HP2: native details remain usable without JavaScript. */
(() => {
  'use strict';
  const root = document.querySelector('[data-lpp-navigation]');
  if (!root) return;
  const content = root.querySelector('#lpp-nav-content');
  const toggle = root.querySelector('.lpp-nav__toggle');
  const label = toggle.querySelector('[data-lpp-toggle-label]');
  const disclosures = Array.from(root.querySelectorAll('[data-lpp-disclosure]'));
  const mobile = window.matchMedia('(max-width: 1279px)');
  const drawer = document.getElementById('notification-drawer');
  function closePanels(except = null) {
    disclosures.forEach(panel => {
      if (panel === except) return;
      panel.querySelectorAll('details[open]').forEach(child => { child.open = false; });
      panel.open = false;
    });
  }
  function setMobileOpen(open, restore = false) {
    if (open && !mobile.matches) return;
    if (!open) {
      closePanels();
      if (restore && mobile.matches) toggle.focus();
    }
    content.hidden = mobile.matches && !open;
    toggle.setAttribute('aria-expanded', String(mobile.matches && open));
    label.textContent = mobile.matches && open ? 'Close' : 'Menu';
  }
  function syncLayout() {
    const focused = document.activeElement;
    const wasInside = content.contains(focused);
    const wasToggle = focused === toggle;
    toggle.hidden = !mobile.matches;
    if (mobile.matches && wasInside) setMobileOpen(true);
    else if (mobile.matches) setMobileOpen(false);
    else {
      content.hidden = false;
      toggle.setAttribute('aria-expanded', 'false');
      label.textContent = 'Menu';
    }
    if (!mobile.matches && wasToggle) root.querySelector('.lpp-nav__top-link').focus();
  }
  root.setAttribute('data-lpp-enhanced', '');
  syncLayout();
  mobile.addEventListener('change', syncLayout);
  toggle.addEventListener('click', () => setMobileOpen(content.hidden, !content.hidden));
  disclosures.forEach(panel => {
    panel.querySelector('summary').addEventListener('click', () => {
      if (!panel.open) closePanels(panel);
    });
    panel.addEventListener('toggle', () => {
      if (panel.open) closePanels(panel);
    });
  });
  document.addEventListener('click', event => {
    if (drawer?.open || drawer?.contains(event.target)) return;
    if (!root.contains(event.target)) {
      if (mobile.matches && !content.hidden) setMobileOpen(false, content.contains(document.activeElement));
      else closePanels();
    }
  });
  root.addEventListener('focusout', event => {
    if (drawer?.open || (event.relatedTarget && drawer?.contains(event.relatedTarget))) return;
    if (event.relatedTarget && !root.contains(event.relatedTarget)) {
      if (mobile.matches) setMobileOpen(false);
      else closePanels();
    }
  });
  root.addEventListener('keydown', event => {
    if (event.key !== 'Escape' || drawer?.open) return;
    const workspace = event.target.closest('[data-workspace-switcher][open]');
    if (workspace) {
      workspace.open = false;
      workspace.querySelector('summary').focus();
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    const open = disclosures.find(panel => panel.open);
    if (open) {
      closePanels();
      open.querySelector('summary').focus();
      event.preventDefault();
    } else if (mobile.matches && !content.hidden) {
      setMobileOpen(false, true);
      event.preventDefault();
    }
  });
})();
