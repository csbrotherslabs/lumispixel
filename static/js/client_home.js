(() => {
  'use strict';
  if (!window.HTMLDialogElement || !HTMLDialogElement.prototype.showModal) return;
  document.querySelectorAll('[data-home-popup]').forEach(trigger => {
    const panel = document.querySelector(trigger.hash);
    const dialog = document.createElement('dialog');
    dialog.setAttribute('aria-labelledby', panel.getAttribute('aria-labelledby'));
    panel.replaceWith(dialog);
    const close = document.createElement('button');
    close.type = 'button';
    close.className = 'home-close';
    close.setAttribute('aria-label', 'Close');
    close.textContent = '×';
    dialog.append(panel, close);
    trigger.setAttribute('aria-haspopup', 'dialog');
    trigger.addEventListener('click', event => {
      event.preventDefault();
      dialog.showModal();
    });
    close.onclick = () => dialog.close();
    dialog.onclick = event => {
      if (event.target === dialog) dialog.close();
    };
    let pending;
    const form = panel.querySelector('form');
    dialog.onclose = () => {
      pending?.abort();
      form?.reset();
      panel.querySelector('[role=alert]')?.remove();
      trigger.focus({preventScroll:true});
    };
    if (panel.hasAttribute('data-error') || location.hash === trigger.hash) dialog.showModal();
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
})();
