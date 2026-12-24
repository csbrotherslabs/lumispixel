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
