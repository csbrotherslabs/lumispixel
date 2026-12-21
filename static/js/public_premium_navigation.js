/* HP2: native details remain usable without JavaScript. */
(() => {
  'use strict';
  const root = document.querySelector('[data-lpp-navigation]');
  if (!root) return;
  const content = root.querySelector('#lpp-nav-content');
  const toggle = root.querySelector('.lpp-nav__toggle');
  const label = toggle.querySelector('[data-lpp-toggle-label]');
  const nativeMenu = root.querySelector('[data-lpp-native-menu]');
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
    if (nativeMenu) nativeMenu.open = mobile.matches && open;
    content.hidden = mobile.matches && !open;
    toggle.setAttribute('aria-expanded', String(mobile.matches && open));
    label.textContent = mobile.matches && open ? 'Close' : 'Menu';
  }
  function syncLayout() {
    const focused = document.activeElement;
    const wasInside = content.contains(focused);
    const wasToggle = focused === toggle;
    toggle.hidden = !mobile.matches;
    if (mobile.matches && (wasInside || nativeMenu?.open)) setMobileOpen(true);
    else if (mobile.matches) setMobileOpen(false);
    else {
      if (nativeMenu) nativeMenu.open = false;
      content.hidden = false;
      toggle.setAttribute('aria-expanded', 'false');
      label.textContent = 'Menu';
    }
    if (!mobile.matches && wasToggle) root.querySelector('.lpp-nav__top-link').focus();
  }
  // Browser focus scrolling can leave a link beneath the fixed header.
  // Only adjust public main/footer controls, never top-layer dialogs or
  // the navigation's own independently scrolling menu.
  document.addEventListener('focusin', event => {
    const target = event.target;
    if (!target.matches('a,button,summary,input,select,textarea,[tabindex]') ||
        target.id === 'main-content' || root.contains(target) ||
        target.closest('dialog,[role="dialog"]') ||
        !target.closest('#main-content,[data-lpp-footer]')) return;
    const bounds = target.getBoundingClientRect();
    const headerBottom = root.getBoundingClientRect().bottom;
    if (bounds.top < headerBottom + 8 && bounds.bottom > 0 &&
        headerBottom + 8 < window.innerHeight) {
      window.scrollBy({top: bounds.top - headerBottom - 8, behavior: 'instant'});
    }
  });
  root.setAttribute('data-lpp-enhanced', '');
  syncLayout();
  // Start observing only after the enhanced mobile menu is collapsed. An
  // inert data attribute prevents the preload scanner requesting originals
  // for closed menus or workspace disclosures, even on a cold navigation.
  const deferredImages = Array.from(root.querySelectorAll('img[data-lpp-nav-image]'));
  function loadNavImage(image) {
    const url = image.getAttribute('data-lpp-nav-image');
    if (!url) return;
    const placeholder = image.getAttribute('src');
    image.removeAttribute('data-lpp-nav-image');
    image.addEventListener('error', () => { image.src = placeholder; }, {once: true});
    image.src = url;
  }
  if (deferredImages.length && 'IntersectionObserver' in window) {
    const imagesObserver = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        imagesObserver.unobserve(entry.target);
        loadNavImage(entry.target);
      }
    });
    deferredImages.forEach(image => imagesObserver.observe(image));
  } else if (deferredImages.length) {
    // Older engines: check only on explicit layout/disclosure/scroll changes.
    function loadVisibleImages() {
      for (const image of deferredImages) {
        if (image.hasAttribute('data-lpp-nav-image') && image.getClientRects().length) loadNavImage(image);
      }
    }
    loadVisibleImages();
    root.addEventListener('toggle', loadVisibleImages, true);
    toggle.addEventListener('click', () => requestAnimationFrame(loadVisibleImages));
    mobile.addEventListener('change', () => requestAnimationFrame(loadVisibleImages));
  }
  mobile.addEventListener('change', syncLayout);
  toggle.addEventListener('click', event => {
    // Native summary is usable before enhancement. Afterwards the existing
    // navigation controller owns the same disclosure state and focus logic.
    if (nativeMenu) event.preventDefault();
    setMobileOpen(content.hidden, !content.hidden);
  });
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
