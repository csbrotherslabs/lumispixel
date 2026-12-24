(() => {
  'use strict';
  const strip = document.querySelector('.home-discovery');
  if (!strip) return;
  let active;
  strip.querySelectorAll('[data-home-toggle]').forEach(link => {
    const panel = strip.querySelector(link.hash);
    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = link.className;
    trigger.dataset.homeToggle = '';
    trigger.append(...link.childNodes);
    link.replaceWith(trigger);
    trigger.setAttribute('aria-controls', panel.id);
    trigger.setAttribute('aria-expanded', 'false');
    panel.hidden = true;
    panel.dataset.ready = '';
    let pending;
    const form = panel.querySelector('form');
    function collapse() {
      pending?.abort();
      form?.reset();
      panel.querySelector('[role=alert]')?.remove();
      panel.hidden = true;
      trigger.setAttribute('aria-expanded', 'false');
      active = null;
    }
    function toggle() {
      if (!panel.hidden) return collapse();
      active?.collapse();
      active = {trigger, collapse};
      panel.hidden = false;
      trigger.setAttribute('aria-expanded', 'true');
    }
    trigger.addEventListener('click', toggle);
    if (panel.hasAttribute('data-error') || location.hash === '#' + panel.id) toggle();
    if (!form?.matches('[data-selfie]')) return;
    const file = form.elements.selfie;
    const status = form.querySelector('output');
    file.onchange = () => {
      file.setCustomValidity(file.files[0]?.size > 5242880 ? 'Choose a photo up to 5 MB.' : '');
    };
    form.onreset = () => file.setCustomValidity('');
    form.onsubmit = async event => {
      event.preventDefault();
      const request = new AbortController();
      pending = request;
      event.submitter.disabled = true;
      status.textContent = 'Searching…';
      try {
        const response = await fetch(form.action, {method:'POST', body:new FormData(form),
          mode:'same-origin', redirect:'error', signal:request.signal});
        if (!response.ok) throw new Error();
        const {results} = await response.json();
        if (!Array.isArray(results)) throw new Error();
        status.textContent = results.length === 1 ? '1 matching gallery.' : results.length + ' matching galleries.';
      } catch {
        if (!request.signal.aborted) status.textContent = 'Search unavailable. Check your photo and permission or try again later.';
      } finally {
        file.value = '';
        event.submitter.disabled = false;
      }
    };
  });
  strip.addEventListener('keydown', event => {
    if (event.key === 'Escape' && active) {
      active.trigger.focus();
      active.collapse();
    }
  });
})();
