(() => {
  const forms = document.querySelectorAll('.gd-form');
  for (const form of forms) {
    form.addEventListener('submit', event => {
      if (form.getAttribute('aria-busy') === 'true') {
        event.preventDefault();
        return;
      }
      form.setAttribute('aria-busy', 'true');
      form.querySelector('button').disabled = true;
      form.querySelector('.gd-busy').hidden = false;
    });
  }
  window.addEventListener('pageshow', event => {
    if (event.persisted && forms.length) window.location.reload();
  });
})();

(() => {
  const cover = document.querySelector('.oa-cover img');
  if (cover) {
    cover.addEventListener('error', () => { cover.hidden = true; });
    if (cover.complete && !cover.naturalWidth) cover.hidden = true;
  }
})();

(() => {
  document.querySelectorAll('.gd-preview img').forEach(image => {
    const fallback = () => image.hidden = true;
    image.addEventListener('error', fallback);
    if (image.complete && !image.naturalWidth) fallback();
  });
  const page = document.querySelector('.oa-page');
  if (!page) return;
  function reveal() {
    const target = document.getElementById(location.hash.slice(1));
    if (!target || !page.contains(target)) return;
    const panel = target.matches('details.oa-panel, details.gd-action') ? target :
      target.id === 'gallery-deletion' ? target.querySelector('.oa-delete') : null;
    if (!panel) return;
    panel.open = true;
    panel.querySelector('summary').focus({preventScroll: true});
    target.scrollIntoView({block: 'start'});
  }
  window.addEventListener('hashchange', reveal);
  reveal();
})();

(() => {
  const links = document.querySelectorAll('.gd-zoom');
  if (!links.length || !window.HTMLDialogElement?.prototype.showModal) return;
  const dialog = document.createElement('dialog');
  dialog.className = 'gd-lightbox';
  dialog.setAttribute('aria-labelledby', 'gd-preview-title');
  dialog.innerHTML = '<header><span id="gd-preview-title"></span><button type="button" aria-label="Close preview" autofocus>×</button></header>';
  const title = dialog.querySelector('span');
  document.body.append(dialog);
  dialog.querySelector('button').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener('close', () => dialog.querySelector('img')?.remove());
  for (const link of links) {
    link.setAttribute('aria-haspopup', 'dialog');
    link.addEventListener('click', event => {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      const image = new Image();
      image.referrerPolicy = 'no-referrer';
      image.alt = link.getAttribute('aria-label');
      title.textContent = image.alt;
      image.onerror = () => {
        if (!image.isConnected) return;
        image.hidden = true;
        title.textContent = 'Preview unavailable. Close and refresh the page to retry.';
      };
      dialog.append(image);
      dialog.showModal();
      image.src = link.href;
    });
  }
})();
